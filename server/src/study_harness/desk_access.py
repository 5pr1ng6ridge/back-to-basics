"""书桌侧边栏的访问控制：本机直接用；局域网 / Tailscale 上的设备（例如 iPad）先配对一次。

侧边栏里的 Claude 能读写学习库、运行命令（默认自动执行），所以：

- 本机：对端是回环地址、Host 是本机名字（挡 DNS 重绑定）。直接可用；只有本机能生成配对码、移除设备。
- 别的设备：对端必须是局域网 / Tailscale 地址，Host 是 IP 或局域网里的名字，并且带着配对时发的设备令牌
  （HttpOnly、SameSite=Strict 的 cookie）。配对码 6 位、5 分钟有效、输错 5 次作废；令牌只存哈希，
  放在学习库的 .claude/desk-devices.json（每台机器自己的，不随库同步）。
- 所有写操作还要求 JSON 请求体，且 Origin 若存在必须就是本站（挡别的网页代发）。
- 带转发头的请求一律拒绝：书桌不该躲在反向代理后面对外开放。
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import ipaddress
import re
import secrets
import threading
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from . import paths, store

DEVICES_FILE = Path(".claude") / "desk-devices.json"
COOKIE = "study_device"
COOKIE_AGE = 400 * 24 * 3600  # 浏览器允许的最长期限
CODE_TTL = 300
CODE_TRIES = 5
SEEN_EVERY = 600
LOCAL_NAMES = {"localhost", "127.0.0.1", "::1"}
_NETWORKS = [ipaddress.ip_network(n) for n in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",  # 家庭 / 办公局域网
    "100.64.0.0/10", "fd7a:115c:a1e0::/48",          # Tailscale
    "169.254.0.0/16", "fe80::/10", "fc00::/7")]      # 链路本地、IPv6 私有地址
_LAN_SUFFIXES = (".local", ".lan", ".home", ".home.arpa", ".internal", ".localdomain", ".ts.net")
_FORWARDED = ("forwarded", "x-forwarded-for", "x-forwarded-host", "x-real-ip")

NOT_LAN = ("侧边栏里的 Claude 能读写学习库、运行命令，只对运行书桌的电脑，"
           "以及同一局域网（或 Tailscale）里配对过的设备开放。")
PAIR_FIRST = "这台设备还没配对。"
BAD_ORIGIN = "请求来源不对：只接受书桌自己页面发来的操作。"


class PairError(ValueError):
    """配对码不对、过期或已作废。"""


def _ip(address: Any) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        ip = ipaddress.ip_address(str(address or "").split("%")[0])
    except ValueError:
        return None
    mapped = getattr(ip, "ipv4_mapped", None)
    return mapped or ip


def is_loopback(address: Any) -> bool:
    ip = _ip(address)
    return bool(ip and ip.is_loopback)


def is_lan(address: Any) -> bool:
    ip = _ip(address)
    return bool(ip and any(ip.version == net.version and ip in net for net in _NETWORKS))


def request_host(request) -> str | None:
    try:
        return urlsplit("//" + request.headers.get("host", "")).hostname
    except ValueError:
        return None


def lan_host_name(host: str | None) -> bool:
    """别的设备打开书桌用的地址：IP、单段主机名或局域网常见后缀；别的域名（DNS 重绑定）不认。"""
    if not host:
        return False
    host = host.lower().rstrip(".")
    return _ip(host) is not None or "." not in host or host.endswith(_LAN_SUFFIXES)


def client_address(request) -> str | None:
    return request.client.host if request.client else None


def classify(request) -> str:
    """'local'（运行书桌的电脑）、'lan'（局域网 / Tailscale 上的别的设备）或 'blocked'。"""
    if any(name in request.headers for name in _FORWARDED):
        return "blocked"
    client, host = client_address(request), request_host(request)
    if is_loopback(client) and host in LOCAL_NAMES:
        return "local"
    if (is_loopback(client) or is_lan(client)) and lan_host_name(host):
        return "lan"
    return "blocked"


def same_origin_write(request) -> bool:
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        return False
    origin = request.headers.get("origin")
    return origin is None or origin == f"{request.url.scheme}://{request.headers.get('host')}"


def device_name(value: Any, user_agent: str = "") -> str:
    name = " ".join(str(value or "").split())[:40]
    if name:
        return name
    for needle, guess in (("iPad", "iPad"), ("iPhone", "iPhone"), ("Android", "Android 设备"),
                          ("Macintosh", "Mac"), ("Windows", "Windows 电脑"), ("Linux", "Linux 电脑")):
        if needle in (user_agent or ""):
            return guess
    return "设备"


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class Devices:
    """一个学习库配对过的设备，以及电脑上当前显示的配对码（只在内存里）。"""

    def __init__(self, root: Path):
        self.path = Path(root) / DEVICES_FILE
        self.lock = threading.Lock()
        self._code: tuple[str, float] | None = None
        self._tries = 0
        self._seen: dict[str, float] = {}

    def _read(self) -> list[dict]:
        try:
            data = store.read_json(self.path, {}) or {}
        except (OSError, ValueError):
            return []
        rows = data.get("devices") if isinstance(data, dict) else None
        return [row for row in rows or [] if isinstance(row, dict)
                and isinstance(row.get("id"), str) and isinstance(row.get("token"), str)]

    def _write(self, rows: list[dict]) -> None:
        store.write_json(self.path, {"v": 1, "devices": rows})

    def listing(self) -> list[dict]:
        with self.lock:
            return [{k: row.get(k) for k in ("id", "name", "paired", "last_seen", "last_ip")} for row in self._read()]

    def pending(self) -> int | None:
        """配对码还剩几秒；没有则 None。"""
        with self.lock:
            if self._code is None:
                return None
            left = self._code[1] - time.monotonic()
            if left <= 0:
                self._code = None
                return None
            return int(left)

    def new_code(self) -> dict:
        with self.lock:
            code = f"{secrets.randbelow(10 ** 6):06d}"
            self._code, self._tries = (code, time.monotonic() + CODE_TTL), 0
            return {"code": code, "expires_in": CODE_TTL}

    def cancel_code(self) -> None:
        with self.lock:
            self._code = None

    def pair(self, code: Any, name: str, ip: str | None) -> tuple[str, dict]:
        """核对配对码；成功则记下设备、返回 (令牌, 设备)。令牌只在这一次交给浏览器。"""
        digits = re.sub(r"\s", "", str(code or ""))
        with self.lock:
            current = self._code
            if current is None or time.monotonic() > current[1]:
                self._code = None
                raise PairError("电脑上没有正在显示的配对码，或者已经过期。请在电脑的侧边栏点「⋯」→「设备」→「配对新设备」。")
            if not (digits.isascii() and digits.isdigit() and hmac.compare_digest(digits, current[0])):
                self._tries += 1
                if self._tries >= CODE_TRIES:
                    self._code = None
                    raise PairError("输错太多次，这个配对码已作废。请在电脑上重新生成。")
                raise PairError(f"配对码不对，还能再试 {CODE_TRIES - self._tries} 次。")
            self._code = None
            token, now = secrets.token_urlsafe(32), paths.now_iso()
            device = {"id": uuid.uuid4().hex[:10], "name": name, "token": _hash(token),
                      "paired": now, "last_seen": now, "last_ip": ip}
            self._write([*self._read(), device])
            self._seen[device["id"]] = time.monotonic()
            return token, {k: v for k, v in device.items() if k != "token"}

    def verify(self, token: Any, ip: str | None) -> dict | None:
        if not isinstance(token, str) or not token:
            return None
        digest = _hash(token)
        with self.lock:
            rows = self._read()
            device = next((row for row in rows if hmac.compare_digest(row["token"], digest)), None)
            if device is None:
                return None
            now = time.monotonic()
            if now - self._seen.get(device["id"], 0) > SEEN_EVERY or device.get("last_ip") != ip:
                self._seen[device["id"]] = now
                device["last_seen"], device["last_ip"] = paths.now_iso(), ip
                # 只是「最近使用」的记录，写不进去不影响使用。
                with contextlib.suppress(OSError):
                    self._write(rows)
            return {k: v for k, v in device.items() if k != "token"}

    def remove(self, device_id: Any) -> bool:
        with self.lock:
            rows = self._read()
            kept = [row for row in rows if row["id"] != device_id]
            if len(kept) == len(rows):
                return False
            self._write(kept)
            self._seen.pop(str(device_id), None)
            return True


_devices: dict[str, Devices] = {}
_devices_lock = threading.Lock()


def devices_for(study) -> Devices:
    key = str(Path(study.root).resolve())
    with _devices_lock:
        found = _devices.get(key)
        if found is None:
            found = _devices[key] = Devices(Path(study.root))
        return found


def reset_for_tests() -> None:
    with _devices_lock:
        _devices.clear()
