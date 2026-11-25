"""Crash-safe file IO. Every state write in the harness goes through here.

Windows specifics: Obsidian, antivirus and the search indexer briefly hold files
open, so os.replace can fail with WinError 5/32 — we retry for a short while.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any, Iterator

from ruamel.yaml import YAML

_RETRY_SECONDS = 3.0


def _retry(fn, *args):
    deadline = time.monotonic() + _RETRY_SECONDS
    delay = 0.02
    while True:
        try:
            return fn(*args)
        except PermissionError:
            if time.monotonic() > deadline:
                raise
            time.sleep(delay)
            delay = min(delay * 2, 0.25)


def atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        _retry(os.replace, tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def atomic_write_text(path: Path, text: str) -> None:
    # newline="" semantics: we write exactly the given text, LF line endings.
    atomic_write_bytes(path, text.encode("utf-8"))


def read_text(path: Path, default: str | None = None) -> str:
    try:
        return _retry(path.read_bytes).decode("utf-8")
    except FileNotFoundError:
        if default is None:
            raise
        return default


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(read_text(path))
    except FileNotFoundError:
        return default


def dumps_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


def write_json(path: Path, obj: Any) -> None:
    atomic_write_text(path, dumps_json(obj))


def _yaml() -> YAML:
    y = YAML(typ="safe", pure=True)
    y.default_flow_style = False
    y.allow_unicode = True
    y.sort_base_mapping_type_on_output = False  # keep key order
    return y


def loads_yaml(text: str) -> Any:
    return _yaml().load(text)


def dumps_yaml(obj: Any) -> str:
    buf = io.StringIO()
    _yaml().dump(obj, buf)
    return buf.getvalue()


def read_yaml(path: Path, default: Any = None) -> Any:
    try:
        return loads_yaml(read_text(path))
    except FileNotFoundError:
        return default


def write_yaml(path: Path, obj: Any) -> None:
    atomic_write_text(path, dumps_yaml(obj))


@contextlib.contextmanager
def file_lock(path: Path, timeout: float = 10.0) -> Iterator[None]:
    """Cross-process exclusive lock on <path>.lock (byte-range lock, auto-released on crash)."""
    lock_path = path.with_name(path.name + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    f = open(lock_path, "a+b")
    deadline = time.monotonic() + timeout
    try:
        if os.name == "nt":
            import msvcrt

            while True:
                try:
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.monotonic() > deadline:
                        raise TimeoutError(f"lock busy: {lock_path}")
                    time.sleep(0.02)
            try:
                yield
            finally:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            while True:
                try:
                    fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    if time.monotonic() > deadline:
                        raise TimeoutError(f"lock busy: {lock_path}")
                    time.sleep(0.02)
            try:
                yield
            finally:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)
    finally:
        f.close()


def append_jsonl(path: Path, obj: Any) -> None:
    line = json.dumps(obj, ensure_ascii=False) + "\n"
    with file_lock(path):
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "ab") as f:
            f.write(line.encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())


def read_jsonl(path: Path) -> list[Any]:
    try:
        text = read_text(path)
    except FileNotFoundError:
        return []
    out = []
    for line in text.splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue  # a torn last line from a crash; skip it
    return out


def rewrite_jsonl(path: Path, objs: list[Any]) -> None:
    """Replace the whole file. Caller must hold file_lock(path)."""
    atomic_write_text(path, "".join(json.dumps(o, ensure_ascii=False) + "\n" for o in objs))


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
