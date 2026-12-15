"""书桌侧边栏里的 Claude 会话：书桌只转发，AI 的活仍由 Claude Code 干。

书桌服务在学习库目录里用无界面模式（stream-json）托管一个 Claude Code 进程，插件、技能、
hook、MCP 与终端里完全相同。侧边栏发来的话加上当前页面的上下文写进进程的 stdin；进程的
输出整理成条目（提问 / 回复 / 工具 / 授权 / 提示）推给浏览器；需要授权的工具调用由侧边栏
的「允许 / 拒绝」回答。会话 id 存在 .claude/desk-chat.json（每台机器自己的，不随库同步），
终端里 `claude --resume <id>` 能接着同一段对话。

进程在一轮对话结束后保留，下一句话不必重新启动；空闲一段时间后关闭，下次再用 --resume 接上。
会话能读写学习库、运行命令，HTTP 层只允许本机访问（见 viewer_http）。
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
import uuid
from collections import deque
from pathlib import Path
from typing import Any

from . import desk_history, labels, paths, store, teaching

log = logging.getLogger("study_harness.desk_chat")

STATE_FILE = Path(".claude") / "desk-chat.json"
PROMPT_FILE = Path(".claude") / "desk-chat-prompt.md"
MAX_ITEMS = 400
MAX_TEXT = 20000
MAX_SELECTION = 1500
PREVIEW = 1500
IDLE_SECONDS = 20 * 60
STOP_GRACE = 8.0
# 侧边栏的两种权限模式：auto = 自动执行（Claude Code 的 bypassPermissions，学习者在书桌里选的默认）；
# ask = 逐次询问（default，需要授权的操作在侧边栏弹「允许 / 拒绝」）。两种模式下 hook 的拦截都照常生效。
MODES = {"auto": "bypassPermissions", "ask": "default"}
DEFAULT_MODE = "auto"
_DROP_ENV = {"CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SSE_PORT"}

SYSTEM_PROMPT = """\
你在「学习书桌」网页右侧的侧边栏里和学习者对话。学习者看不到终端，只看到你的文字回复（按 Markdown 渲染，\
公式用 $…$ 或 $$…$$，KaTeX）；工具调用在侧边栏里只显示成一行摘要。学习者默认让你自动执行操作，也可以在侧边栏切换成\
逐次询问，那时需要授权的操作会弹出「允许 / 拒绝」。自动执行时更要谨慎：删改学习者自己写的内容、运行有破坏性的命令之前，先用文字问一句。
学习者可能在电脑上，也可能在同一局域网里的 iPad 上；iPad 上没有终端，也打不开本机的文件路径。
学习者消息开头的 <desk-context> 是书桌自动附上的：此刻在看哪一页、原书栏翻到哪一页、选中了哪段文字。\
它不是学习者打的字，不要复述它；理解「这页」「这里」「这个定理」时以它为准。上下文里给出了课程时，\
直接按它调用 course_open，不必再问学习者选哪门课。
学习者在讲义页说「继续」就是接着上课：先用 teach 技能，取回并回应新的作答，再按授课模式往下讲。
回复里提到库里的节点（碎片或笔记）时写成 [标题](node:<id>)，引用原书页写成 [p.88](cite:<sid>/88)，\
书桌会把它们变成可点的链接。回复保持简短，一次只推进一步；不要使用需要终端交互的功能。
学习者能在侧边栏翻回以前的对话，但对话记录会被定期清理，学习者也很少回去翻：学习者在对话里的作答、你讲出的有价值的解释，\
按 teach / notes 技能写回讲义或笔记。
消息里的「附图」是学习者在原书页或讲义的图上圈出的部分（圈外的部分调淡了），回答时针对圈中的内容。"""


class Busy(RuntimeError):
    """上一轮还没结束。"""


def claude_command() -> list[str] | None:
    """本机的 claude 可执行文件；STUDY_CLAUDE 可指定路径。"""
    override = os.environ.get("STUDY_CLAUDE", "").strip()
    if override:
        return [override]
    found = shutil.which("claude")
    if found:
        return [found]
    local = Path.home() / ".local" / "bin" / ("claude.exe" if sys.platform == "win32" else "claude")
    return [str(local)] if local.is_file() else None


def _child_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in _DROP_ENV and not k.startswith(("RAFT_", "SLOCK_"))}
    env["STUDY_DESK_CHAT"] = "1"
    # study-hook / study-mcp 由 uv tool 装在 ~/.local/bin；从桌面或服务启动的书桌未必带着它。
    local = str(Path.home() / ".local" / "bin")
    parts = env.get("PATH", "").split(os.pathsep)
    if Path(local).is_dir() and local not in parts:
        env["PATH"] = os.pathsep.join([*parts, local]) if env.get("PATH") else local
    return env


def _clip(text: str, limit: int = PREVIEW) -> str:
    text = str(text)
    return text if len(text) <= limit else text[:limit] + f"…（共 {len(text)} 字）"


def _preview(value: Any) -> str:
    if isinstance(value, str):
        return _clip(value)
    try:
        return _clip(json.dumps(value, ensure_ascii=False, indent=1))
    except (TypeError, ValueError):
        return _clip(repr(value))


def _result_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
            elif isinstance(block, dict) and block.get("type") == "image":
                parts.append("[图片]")
        return "\n".join(parts)
    return "" if content is None else str(content)


def _one_line(value: Any, limit: int = 90) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


class ChatSession:
    """一个学习库的侧边栏会话。所有状态在 self.lock 下修改；读线程逐行处理进程输出。"""

    def __init__(self, root: Path, *, command: list[str] | None = None, idle_seconds: float = IDLE_SECONDS):
        self.root = Path(root)
        self._command = command
        self.idle_seconds = idle_seconds
        self.lock = threading.RLock()
        self.version = 0
        self.turns = 0
        self.items: list[dict] = []
        self.epoch = uuid.uuid4().hex[:12]
        self.session_id = str(uuid.uuid4())
        self.started = False
        self.busy = False
        self.phase = "idle"
        self.model: str | None = None
        self.mode = DEFAULT_MODE
        self.proc: subprocess.Popen | None = None
        self._shown: dict[str, str] = {}  # 这段对话里 Claude 最近看到的教学守则和各模式提示词
        self._stderr: deque[str] = deque(maxlen=20)
        self._pending: dict[str, dict] = {}
        self._tools: dict[str, dict] = {}
        self._message_id: str | None = None
        self._interrupted = False
        self._saw_init = False
        self._resumed = False
        self._retried = False
        self._turn: tuple[str, str, dict | None, list[dict]] | None = None
        self._last_active = time.monotonic()
        self._reaper: threading.Thread | None = None
        self._load()

    # ------------------------------------------------------------ 状态与持久化

    @property
    def state_path(self) -> Path:
        return self.root / STATE_FILE

    def command(self) -> list[str] | None:
        return self._command if self._command is not None else claude_command()

    def _load(self) -> None:
        try:
            data = store.read_json(self.state_path, {}) or {}
        except (OSError, ValueError):
            log.warning("无法读取侧边栏本地记录，将打开新会话")
            return
        if not isinstance(data, dict):
            return
        if data.get("mode") in MODES:
            self.mode = data["mode"]
        sid = data.get("session_id")
        try:
            self.session_id = str(uuid.UUID(str(sid)))
            self.started = bool(data.get("started"))
        except ValueError:
            return
        items = [it for it in data.get("items") or [] if isinstance(it, dict) and isinstance(it.get("id"), str)]
        for n, item in enumerate(items[-MAX_ITEMS:], 1):
            item = {k: v for k, v in item.items() if not k.startswith("_")}
            item["v"] = n
            item.pop("streaming", None)
            if item.get("kind") == "permission" and item.get("status") == "pending":
                item["status"] = "expired"
            if item.get("kind") == "tool" and item.get("status") == "running":
                item["status"] = "stopped"
            self.items.append(item)
        self.version = len(self.items)

    def _save(self) -> None:
        items = [{k: v for k, v in it.items() if not k.startswith("_") and k != "v"} for it in self.items[-MAX_ITEMS:]
                 if not (it.get("kind") == "assistant" and not it.get("streaming") and not str(it.get("text", "")).strip())]
        try:
            store.write_json(self.state_path, {"v": 1, "session_id": self.session_id, "started": self.started, "mode": self.mode,
                                               "updated": paths.now_iso(), "items": items})
        except OSError:
            log.exception("侧边栏会话状态写入失败")

    def _touch(self, item: dict) -> dict:
        self.version += 1
        item["v"] = self.version
        return item

    def _add(self, kind: str, **fields) -> dict:
        item = self._touch({"id": uuid.uuid4().hex[:10], "kind": kind, **fields})
        self.items.append(item)
        if len(self.items) > MAX_ITEMS:
            del self.items[: len(self.items) - MAX_ITEMS]
        return item

    def _notice(self, text: str, tone: str = "info") -> None:
        self._add("notice", text=text, tone=tone)

    def _set_phase(self, phase: str) -> None:
        if self.phase != phase:
            self.phase = phase
            self.version += 1

    def _prompt_file(self) -> Path:
        path = self.root / PROMPT_FILE
        if store.read_text(path, "") != SYSTEM_PROMPT:
            store.atomic_write_text(path, SYSTEM_PROMPT)
        return path

    def snapshot(self, since: int | None = None, epoch: str | None = None) -> dict:
        with self.lock:
            full = since is None or epoch != self.epoch or since > self.version
            items = self.items if full else [it for it in self.items if it["v"] > since]
            return {"epoch": self.epoch, "version": self.version, "full": full, "busy": self.busy,
                    "phase": self.phase, "session_id": self.session_id if self.started else None,
                    "model": self.model, "turns": self.turns, "mode": self.mode,
                    "items": [{k: v for k, v in it.items() if not k.startswith("_")} for it in items]}

    # ------------------------------------------------------------ 进程

    def _spawn(self) -> None:
        command = self.command()
        if not command:
            raise FileNotFoundError("没找到 claude 命令。装好 Claude Code 后重启书桌，或用 STUDY_CLAUDE 指定路径。")
        args = [*command, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
                "--include-partial-messages", "--permission-prompt-tool", "stdio",
                "--append-system-prompt-file", str(self._prompt_file()),
                # 允许中途切换到 bypass；实际用哪种由 --permission-mode 和 set_mode 决定。
                "--allow-dangerously-skip-permissions", "--permission-mode", MODES[self.mode]]
        args += ["--resume", self.session_id] if self.started else ["--session-id", self.session_id]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
        proc = subprocess.Popen(args, cwd=self.root, env=_child_env(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", bufsize=1,
                                creationflags=flags)
        self.proc, self._saw_init, self._resumed = proc, False, self.started
        if not self.started:
            self._shown.clear()
        self._stderr.clear()
        threading.Thread(target=self._read, args=(proc,), name="desk-chat-out", daemon=True).start()
        threading.Thread(target=self._drain, args=(proc,), name="desk-chat-err", daemon=True).start()
        # 进程可能刚启动就退出（例如找不到要接着的会话）：写不进去不算错，读线程会处理它的输出和退出。
        with contextlib.suppress(OSError):
            self._write({"type": "control_request", "request_id": "init-" + uuid.uuid4().hex[:8],
                         "request": {"subtype": "initialize"}})
        if self._reaper is None or not self._reaper.is_alive():
            self._reaper = threading.Thread(target=self._reap, name="desk-chat-idle", daemon=True)
            self._reaper.start()

    def _write(self, obj: dict) -> None:
        proc = self.proc
        if proc is None or proc.stdin is None:
            raise BrokenPipeError("Claude 进程没有在运行。")
        proc.stdin.write(json.dumps(obj, ensure_ascii=False) + "\n")
        proc.stdin.flush()

    def _send_turn(self, text: str, context: str, mode: dict | None, images: list[dict]) -> None:
        """可编辑的提示词随消息发出，不放进系统提示词：Claude Code 每段对话只记录一次系统提示词，之后改了也不生效。"""
        rules, shown = [], {}

        def add(slot: str, head: str, body: str, always: bool = False) -> None:
            fresh = self._shown.get(slot) != body
            if fresh:
                shown[slot] = body
                head += "\n" + "\n".join(f"> {line}" for line in body.removesuffix("\n").split("\n"))
            if fresh or always:
                rules.append(head)

        try:
            add("main", "教学守则（学习者在书桌「设置」里维护，一直有效，以最近一次给出的为准）：", teaching.main_prompt(self.root))
        except (OSError, ValueError):
            log.exception("教学守则读取失败")
        if mode is not None:
            add("mode:" + mode["id"], f"本课程的授课模式：{mode['name']}（id={mode['id']}）。", mode["prompt"], always=True)
        for index, image in enumerate(images, 1):
            label = " ".join(image["label"].splitlines()) or "书桌上圈出的区域"
            rules.append(f"附图 {index}：{label}（学习者在书桌上圈出的部分，图在这条消息里）。")
        if rules:
            before, end, after = context.rpartition("</desk-context>")
            if end and "<desk-context>" in before:
                context = "\n".join([before.rstrip(), *rules, end + after])
            else:
                context = "\n".join(part for part in ("<desk-context>", context, *rules, "</desk-context>") if part)
        if images and not text:
            text = "请看我圈出的这块。"
        body = f"{context}\n\n{text}" if context else text
        content: str | list[dict] = body
        if images:
            content = [{"type": "image", "source": {"type": "base64", "media_type": image["media_type"],
                                                    "data": image["data"]}} for image in images]
            content.append({"type": "text", "text": body})
        self._write({"type": "user", "message": {"role": "user", "content": content}})
        self._shown.update(shown)

    def _drain(self, proc: subprocess.Popen) -> None:
        for line in proc.stderr or ():
            line = line.strip()
            if line:
                self._stderr.append(line[:400])

    def _read(self, proc: subprocess.Popen) -> None:
        for line in proc.stdout or ():
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except ValueError:
                self._stderr.append(line[:400])
                continue
            with self.lock:
                if proc is not self.proc:
                    continue
                try:
                    self._handle(event)
                except Exception:
                    log.exception("处理 Claude 输出失败")
        proc.wait()
        with self.lock:
            self._exited(proc)

    def _stop(self, proc: subprocess.Popen | None) -> None:
        """关 stdin 让 Claude 正常结束（SessionEnd hook 照常运行），超时再结束进程。"""
        if proc is None:
            return

        def finish():
            with contextlib.suppress(OSError):
                if proc.stdin:
                    proc.stdin.close()
            try:
                proc.wait(timeout=STOP_GRACE)
            except subprocess.TimeoutExpired:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
        threading.Thread(target=finish, name="desk-chat-stop", daemon=True).start()

    def _reap(self) -> None:
        while True:
            time.sleep(min(30.0, max(0.2, self.idle_seconds / 4)))
            with self.lock:
                proc = self.proc
                if proc is None:
                    return
                if not self.busy and time.monotonic() - self._last_active > self.idle_seconds:
                    self.proc = None
                    self._stop(proc)
                    return

    def _exited(self, proc: subprocess.Popen) -> None:
        if proc is not self.proc:
            return
        self.proc = None
        if self.busy:
            self._finish_turn()
            tail = [line for line in self._stderr if "connectors are disabled" not in line][-3:]
            detail = "；".join(tail) if tail else f"退出代码 {proc.returncode}"
            self._notice(f"Claude 进程意外结束：{_clip(detail, 400)}", "error")
            self._save()

    # ------------------------------------------------------------ 输出事件

    def _handle(self, event: dict) -> None:
        kind = event.get("type")
        if event.get("parent_tool_use_id"):
            return  # 子任务内部的过程不进侧边栏，只显示子任务本身那一行
        if kind == "system":
            subtype = event.get("subtype")
            if subtype == "init":
                self._saw_init = True
                self.started = True
                self.model = event.get("model") or self.model
                if isinstance(event.get("session_id"), str):
                    self.session_id = event["session_id"]
                self._save()
            elif subtype == "compact_boundary":
                self._shown.clear()
                self._notice("对话太长，Claude 压缩了前面的内容。")
        elif kind == "stream_event":
            self._stream(event.get("event") or {})
        elif kind == "assistant":
            self._assistant(event.get("message") or {})
        elif kind == "user":
            self._tool_results(event.get("message") or {})
        elif kind == "control_request":
            self._control(event)
        elif kind == "control_response":
            response = event.get("response") or {}
            if str(response.get("request_id", "")).startswith("mode-") and response.get("subtype") == "error":
                self._notice(f"切换权限模式没成功：{_clip(response.get('error') or '未知原因', 200)}", "error")
        elif kind == "result":
            self._result(event)

    def _stream(self, ev: dict) -> None:
        kind = ev.get("type")
        if kind == "message_start":
            self._message_id = (ev.get("message") or {}).get("id")
        elif kind == "content_block_start":
            block = ev.get("content_block") or {}
            if block.get("type") == "text":
                self._add("assistant", text="", streaming=True, _mid=self._message_id, _index=ev.get("index"))
                self._set_phase("writing")
            elif block.get("type") in {"thinking", "redacted_thinking"}:
                self._set_phase("thinking")
            elif block.get("type") == "tool_use":
                self._set_phase("tool")
        elif kind == "content_block_delta":
            delta = ev.get("delta") or {}
            if delta.get("type") == "text_delta":
                item = next((it for it in reversed(self.items) if it.get("streaming") and it.get("_mid") == self._message_id
                             and it.get("_index") == ev.get("index")), None)
                if item is not None:
                    item["text"] += str(delta.get("text", ""))
                    self._touch(item)

    def _assistant(self, message: dict) -> None:
        mid = message.get("id")
        for block in message.get("content") or []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text":
                text = str(block.get("text", ""))
                item = next((it for it in self.items if it.get("streaming") and it.get("_mid") == mid), None)
                if item is None:
                    if text.strip():
                        self._add("assistant", text=text)
                    continue
                # 空回复也只标记结束、不删除：增量快照里没有「删除」，浏览器端不显示空条目即可。
                item["text"], item["streaming"] = text, False
                self._touch(item)
            elif block.get("type") == "tool_use":
                name, args = str(block.get("name", "")), block.get("input") or {}
                item = self._add("tool", name=name, label=tool_label(name, args, self.root), input=_preview(args),
                                 status="running")
                if block.get("id"):
                    self._tools[str(block["id"])] = item
                self._set_phase("tool")

    def _tool_results(self, message: dict) -> None:
        content = message.get("content")
        if not isinstance(content, list):
            return
        for block in content:
            if isinstance(block, dict) and block.get("type") == "tool_result":
                item = self._tools.pop(str(block.get("tool_use_id")), None)
                if item is not None:
                    item["status"] = "error" if block.get("is_error") else "done"
                    item["result"] = _clip(_result_text(block.get("content")))
                    self._touch(item)
        self._set_phase("thinking")

    def _control(self, event: dict) -> None:
        request, rid = event.get("request") or {}, event.get("request_id")
        if request.get("subtype") == "can_use_tool":
            name, args = str(request.get("tool_name", "")), request.get("input") or {}
            item = self._add("permission", tool=name, label=tool_label(name, args, self.root),
                             description=_one_line(request.get("description"), 200),
                             input=json.dumps(args, ensure_ascii=False, indent=2), status="pending")
            self._pending[item["id"]] = {"request_id": rid, "input": args, "item": item}
            self._set_phase("permission")
            return
        self._write({"type": "control_response", "response": {
            "subtype": "error", "request_id": rid, "error": f"书桌不支持 {request.get('subtype')}"}})

    def _finish_turn(self) -> None:
        self.busy = False
        self._turn = None
        self._set_phase("idle")
        self._last_active = time.monotonic()
        for item in self.items:
            if item.get("streaming"):
                item["streaming"] = False
                self._touch(item)
        for pending in self._pending.values():
            pending["item"]["status"] = "expired"
            self._touch(pending["item"])
        self._pending.clear()
        for item in self._tools.values():
            item["status"] = "stopped"
            self._touch(item)
        self._tools.clear()
        self.turns += 1

    def _result(self, event: dict) -> None:
        if (event.get("is_error") and self._resumed and not self._saw_init and not self._retried
                and self._turn is not None):
            # 这台电脑上找不到原来的会话记录（换了机器或被清理）：换一个新会话，把这句话重发。
            self._retried = True
            old, self.proc = self.proc, None
            self._stop(old)
            self.session_id, self.started = str(uuid.uuid4()), False
            self._notice("这台电脑上找不到原来的会话记录，已经换成新会话。")
            try:
                self._spawn()
                self._send_turn(*self._turn)
            except (OSError, ValueError) as exc:
                self._finish_turn()
                self._notice(f"Claude 没能启动：{exc}", "error")
            self._save()
            return
        interrupted = self._interrupted
        self._finish_turn()
        if interrupted:
            self._notice("已停止。")
        elif event.get("is_error"):
            raw = event.get("errors")
            errors: list = raw if isinstance(raw, list) else []
            text = event.get("result") or "；".join(str(e) for e in errors) or event.get("subtype") or "未知错误"
            self._notice(f"这一轮出错了：{_clip(text, 400)}", "error")
        self._save()

    # ------------------------------------------------------------ 浏览器调用

    def send(self, text: str, context: str = "", label: str = "", mode: dict | None = None,
             images: list[dict] | None = None) -> None:
        with self.lock:
            if self.busy:
                raise Busy("Claude 还在回答上一句。")
            self.busy, self._interrupted, self._retried = True, False, False
            self._turn = (text, context, mode, images or [])
            self._set_phase("starting")
            item = self._add("user", text=text, **({"context": label} if label else {}))
            if images:
                item["images"] = [{"id": image["name"], **({"label": image["label"]} if image["label"] else {})}
                                  for image in images]
            self._last_active = time.monotonic()
            try:
                if self.proc is None or self.proc.poll() is not None:
                    self._spawn()
            except (OSError, ValueError) as exc:
                self._finish_turn()
                self._notice(f"Claude 没能启动：{exc}", "error")
                self._save()
                return
            try:
                self._send_turn(*self._turn)
            except OSError:
                # 进程刚好退出：读线程收到退出后会结束这一轮并说明原因。
                log.info("写入 Claude 进程失败", exc_info=True)
            self._save()

    def set_mode(self, mode: str) -> None:
        """切换自动执行 / 逐次询问；进程在跑就立刻生效（下一个工具调用起），否则下次启动时带上。"""
        if mode not in MODES:
            raise ValueError("mode 只能是 auto 或 ask。")
        with self.lock:
            if mode == self.mode:
                return
            self.mode = mode
            self._notice("已切换为自动执行：Claude 的操作不再逐次询问。" if mode == "auto"
                         else "已切换为逐次询问：需要授权的操作会先问你。")
            proc = self.proc
            if proc is not None and proc.poll() is None:
                with contextlib.suppress(OSError):
                    self._write({"type": "control_request", "request_id": "mode-" + uuid.uuid4().hex[:8],
                                 "request": {"subtype": "set_permission_mode", "mode": MODES[mode]}})
            self._save()

    def release(self) -> bool:
        """空闲时关掉书桌这边的进程，好让终端 `claude --resume` 独自接着这段对话。"""
        with self.lock:
            if self.busy:
                raise Busy("Claude 还在回答，先停止或等它说完。")
            old, self.proc = self.proc, None
        self._stop(old)
        if old is not None:
            old.wait(timeout=STOP_GRACE + 5)
        return old is not None

    def decide(self, item_id: str, decision: str) -> None:
        with self.lock:
            pending = self._pending.pop(item_id, None)
            if pending is None:
                raise KeyError(item_id)
            allow = decision == "allow"
            response = ({"behavior": "allow", "updatedInput": pending["input"]} if allow else
                        {"behavior": "deny", "message": "学习者在书桌侧边栏里拒绝了这一步。"})
            pending["item"]["status"] = "allowed" if allow else "denied"
            self._touch(pending["item"])
            self._set_phase("tool" if allow else "thinking")
            self._write({"type": "control_response", "response": {
                "subtype": "success", "request_id": pending["request_id"], "response": response}})

    def interrupt(self) -> bool:
        with self.lock:
            proc = self.proc
            if not self.busy or proc is None:
                return False
            self._interrupted = True
            interrupted_turn = self.turns
            with contextlib.suppress(OSError):
                self._write({"type": "control_request", "request_id": "stop-" + uuid.uuid4().hex[:8],
                             "request": {"subtype": "interrupt"}})

        def force():
            time.sleep(STOP_GRACE)
            with self.lock:
                if self.proc is proc and self.busy and self.turns == interrupted_turn:
                    proc.terminate()
        threading.Thread(target=force, name="desk-chat-force", daemon=True).start()
        return True

    def sessions(self) -> list[dict]:
        sessions = desk_history.list_sessions(self.root)
        with self.lock:
            return [{**entry, "current": self.started and entry["id"] == self.session_id} for entry in sessions]

    def switch(self, session_id: str) -> None:
        if not desk_history.is_session_id(session_id):
            raise ValueError("对话 id 不对。")
        with self.lock:
            if self.busy:
                raise Busy("Claude 还在回答，先停止或等它说完。")
            if self.started and self.session_id == session_id:
                return
            items = desk_history.load_items(self.root, session_id)
            self._select_session(session_id, True, items)

    def _select_session(self, session_id: str, started: bool, items: list[dict]) -> None:
        """在锁内替换当前会话，下一次发送时再启动 Claude。"""
        old, self.proc = self.proc, None
        self._stop(old)
        self.session_id, self.started, self.model = session_id, started, None
        self.items, self.epoch = items, uuid.uuid4().hex[:12]
        self._tools.clear()
        self._pending.clear()
        self._shown.clear()
        self.version += 1
        for item in self.items:
            item["v"] = self.version
        self._save()

    def reset(self) -> None:
        with self.lock:
            if self.busy:
                raise Busy("先停止当前这一轮，再开新对话。")
            self._select_session(str(uuid.uuid4()), False, [])

    def close(self) -> None:
        with self.lock:
            old, self.proc = self.proc, None
            self.busy = False
            self._turn = None
        self._stop(old)


def tool_label(name: str, args: Any, root: Path | None = None) -> str:
    """工具调用的一行中文摘要。"""
    args = args if isinstance(args, dict) else {}

    def rel(value: Any) -> str:
        text = str(value or "")
        if root is not None and text:
            try:
                return Path(text).resolve().relative_to(root.resolve()).as_posix()
            except (ValueError, OSError):
                pass
        return text

    path = rel(args.get("file_path") or args.get("notebook_path") or args.get("path"))
    simple = {"Read": "读取", "Write": "写入", "Edit": "修改", "MultiEdit": "修改", "NotebookEdit": "修改"}
    if name in simple:
        return f"{simple[name]} {path}".strip()
    if name in {"Bash", "PowerShell"}:
        return "运行 " + _one_line(args.get("command"), 80)
    if name == "Grep":
        return "搜索 " + _one_line(args.get("pattern"), 60) + (f"（{path}）" if path else "")
    if name == "Glob":
        return "查找文件 " + _one_line(args.get("pattern"), 60)
    if name == "WebFetch":
        return "打开网页 " + _one_line(args.get("url"), 80)
    if name == "WebSearch":
        return "搜索网页 " + _one_line(args.get("query"), 60)
    if name in {"Task", "Agent"}:
        return "子任务 " + _one_line(args.get("description") or args.get("prompt"), 60)
    if name == "Skill":
        return "使用技能 " + _one_line(args.get("skill") or args.get("command"), 40)
    if name in {"TodoWrite", "TaskCreate", "TaskUpdate"}:
        return "更新待办"
    if name.startswith("mcp__"):
        server, _, tool = name[5:].rpartition("__")
        brief = next((_one_line(args[k], 40) for k in ("unit", "id", "title", "query", "sid", "text", "course")
                      if isinstance(args.get(k), (str, int)) and str(args.get(k)).strip()), "")
        prefix = "学习库" if "study" in server else server.split("_")[-1] or server
        return f"{prefix} · {tool}" + (f" {brief}" if brief else "")
    return name


def describe_context(study, ctx: Any) -> tuple[str, str]:
    """把浏览器报来的页面位置整理成 <desk-context> 文本和侧边栏里那行简短标签；读不懂的部分直接略过。"""
    from .context import Course
    if not isinstance(ctx, dict):
        return "", ""
    lines: list[str] = []
    tags: list[str] = []
    page = ctx.get("page")
    cid = ctx.get("course") if isinstance(ctx.get("course"), str) else None
    try:
        course = Course(study, cid) if cid and cid in study.course_ids() else None
    except Exception:
        course = None
    if page == "lesson" and course is not None and isinstance(ctx.get("unit"), str):
        from .course import find_unit
        try:
            unit = find_unit(course, ctx["unit"])
            lesson = course.lesson_md(unit["id"]).resolve().relative_to(study.root.resolve()).as_posix()
            heading = ctx.get("heading") if isinstance(ctx.get("heading"), str) else ""
            lines.append(f"正在读课程「{course.meta().get('title', course.id)}」（course={course.id}）的单元"
                         f"「{unit['title']}」（unit={unit['id']}），讲义文件 {lesson}"
                         + (f"，读到小节「{_one_line(heading, 80)}」" if heading else "") + "。")
            tags.append(unit["title"])
        except Exception:
            log.debug("书桌上下文：单元读取失败", exc_info=True)
    elif page == "outline" and course is not None:
        lines.append(f"正在看课程「{course.meta().get('title', course.id)}」（course={course.id}）的目录。")
        tags.append("课程目录")
    elif page == "node" and isinstance(ctx.get("node"), str):
        from . import nodes
        node = next((n for n in nodes.all_nodes(study) if n.id == ctx["node"]), None)
        if node is not None:
            try:
                where = node.path.resolve().relative_to(study.root.resolve()).as_posix()
            except ValueError:
                where = node.path.name
            kind = "碎片" if node.is_fragment else "笔记"
            lines.append(f"正在看{kind}「{node.title}」（id={node.id}，文件 {where}）。")
            tags.append(node.title)
    elif page == "graph":
        at = ctx.get("at") if isinstance(ctx.get("at"), str) else ""
        lines.append("正在看知识图谱" + (f"，选中了节点 id={_one_line(at, 60)}" if at else "") + "。")
        tags.append("知识图谱")
    elif page == "home":
        lines.append("正在看书桌首页（随手贴、最近碎片、课程列表）。")
        tags.append("书桌首页")
    source = ctx.get("source")
    if isinstance(source, dict) and isinstance(source.get("sid"), str) and isinstance(source.get("pdf"), int):
        try:
            sid, pdf = source["sid"], source["pdf"]
            if Path(sid).name != sid or "\\" in sid or sid in {"", ".", ".."}:
                raise ValueError("材料 id 不合法")
            index, material = study.index(sid), study.material(sid)
            if 1 <= pdf <= index["page_count"]:
                printed = labels.pdf_to_printed(index, pdf)
                where = f"印刷页 {printed}（PDF 第 {pdf} 页）" if printed is not None else f"PDF 第 {pdf} 页"
                lines.append(f"右侧原书栏打开着《{material.get('title', sid)}》（sid={sid}）{where}；"
                             "需要时用 page_text / page_image 读这一页。")
                tags.append(f"原书 p.{printed}" if printed is not None else f"原书 PDF {pdf}")
        except Exception:
            log.debug("书桌上下文：原书页读取失败", exc_info=True)
    selection = ctx.get("selection")
    if isinstance(selection, str) and selection.strip():
        quote = _clip(selection.strip(), MAX_SELECTION)
        lines.append("学习者选中了这段文字：\n" + "\n".join("> " + line for line in quote.splitlines()))
        tags.append("选中的文字")
    if not lines:
        return "", ""
    return "<desk-context>\n" + "\n".join(lines) + "\n</desk-context>", " · ".join(tags)


def describe_mode(study, ctx: Any) -> dict | None:
    cid = ctx.get("course") if isinstance(ctx, dict) else None
    if isinstance(cid, str) and cid in study.course_ids():
        return teaching.course_mode(study.root, cid)
    return None


_sessions: dict[str, ChatSession] = {}
_sessions_lock = threading.Lock()


def session_for(study) -> ChatSession:
    key = str(Path(study.root).resolve())
    with _sessions_lock:
        chat = _sessions.get(key)
        if chat is None:
            chat = _sessions[key] = ChatSession(Path(study.root))
        return chat


def reset_for_tests() -> None:
    with _sessions_lock:
        for chat in _sessions.values():
            chat.close()
        _sessions.clear()
