"""读取 Claude Code 的本地对话记录，整理成书桌会话和侧栏条目。"""

from __future__ import annotations

import base64
import json
import os
import re
import stat
import uuid
from collections import deque
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

from . import desk_images

_SUMMARY_LINE = re.compile(rb'"type"\s*:\s*"user"|"custom-title"')
_HIDDEN = ("isSidechain", "isMeta", "isCompactSummary", "isVisibleInTranscriptOnly")
_COMMANDS = ("<local-command", "<command-name>", "<command-message>", "<command-args>", "<bash-input>", "<bash-stdout>")
# 插件技能的斜杠命令（/study:teach 之类）算学习者的提问；/effort、/model 这类内置命令不算。
_SKILL_COMMAND = re.compile(r"<command-name>\s*(/[\w.-]+:[\w.:-]+)\s*</command-name>")
_COMMAND_ARGS = re.compile(r"<command-args>(.*?)</command-args>", re.DOTALL)
_INTERRUPTS = ("[Request interrupted by user]", "[Request interrupted by user for tool use]")
_CONTEXT_END = re.compile(r"^</desk-context>[ \t]*\r?$", re.MULTILINE)
# 书桌发图时在上下文里写的一行；还原历史对话时用它找回每张图的说明。
_IMAGE_LABEL = re.compile(r"^附图 (\d+)：(.*?)（学习者在书桌上圈出的部分，图在这条消息里）。[ \t]*\r?$", re.MULTILINE)
_cache: dict[Path, tuple[int, int, dict | None]] = {}


def transcripts_dir(root: Path) -> Path | None:
    """找到此学习库在 Claude Code 配置目录下的会话目录。"""
    config = os.environ.get("CLAUDE_CONFIG_DIR")
    projects = (Path(config) if config is not None else Path.home() / ".claude") / "projects"
    # Claude Code 按 UTF-16 代码单元替换，补充平面的字符占两个连字符。
    slug = re.sub(r"[^A-Za-z0-9]", lambda match: "--" if ord(match[0]) > 0xFFFF else "-", str(root))
    exact = projects / slug
    try:
        if exact.is_dir():
            return exact
    except OSError:
        pass  # 完整名称可能超过文件系统允许的长度。
    if len(slug) > 200:
        prefix = slug[:200] + "-"
        try:
            return next((p for p in projects.iterdir() if p.name.startswith(prefix) and p.is_dir()), None)
        except OSError:
            pass
    return None


def is_session_id(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        uuid.UUID(value)
    except ValueError:
        return False
    return True


def _entry(line: bytes) -> dict | None:
    try:
        value = json.loads(line)
    except (ValueError, RecursionError):
        return None
    return value if isinstance(value, dict) else None


def _message(entry: dict, seen: set[str]) -> dict | None:
    message = entry.get("message")
    if not isinstance(message, dict) or any(entry.get(flag) for flag in _HIDDEN):
        return None
    uid = entry.get("uuid")
    if isinstance(uid, str) and uid:
        if uid in seen:
            return None
        seen.add(uid)
    return message


def _blocks(message: dict) -> list[dict]:
    content = message.get("content")
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    if isinstance(content, list):
        return [block for block in content if isinstance(block, dict)]
    return []


def _text(block: dict) -> str:
    text = block.get("text")
    return text if block.get("type") == "text" and isinstance(text, str) else ""


def _prompt(blocks: list[dict]) -> tuple[str, list[dict], bool, dict[int, str]]:
    """取学习者的正文、附图来源、书桌标记和书桌写下的附图说明（按序号）。"""
    texts, images, labels = [], [], {}
    for block in blocks:
        text = _text(block).strip()
        if text.startswith(_COMMANDS) and (command := _SKILL_COMMAND.search(text)):
            args = _COMMAND_ARGS.search(text)
            texts.append(" ".join(part for part in (command[1], args[1].strip() if args else "") if part))
        elif text and not text.startswith((*_COMMANDS, *_INTERRUPTS)):
            texts.append(text)
        if (block.get("type") == "image" and isinstance(source := block.get("source"), dict)
                and source.get("type") == "base64" and isinstance(data := source.get("data"), str) and data
                and isinstance(source.get("media_type"), str)):
            images.append(source)
    text = "\n".join(texts)
    desk = text.startswith("<desk-context>")
    if desk and (end := _CONTEXT_END.search(text)) is not None:
        labels = {int(m[1]): m[2].strip() for m in _IMAGE_LABEL.finditer(text[:end.start()])}
        text = text[end.end():].strip()
    return text, images, desk, labels


def _summary(path: Path, mtime_ns: int) -> dict | None:
    from .desk_chat import _one_line

    first, started, entrypoint = True, None, None
    title, custom_title, prompts, desk = "", None, 0, False
    seen: set[str] = set()
    with path.open("rb") as stream:
        for line in stream:
            # 仅在寻找开头的元数据时，才需要解析其它类型的行。
            if not (_SUMMARY_LINE.search(line) or first or (entrypoint is None and b'"entrypoint"' in line)):
                continue
            entry = _entry(line)
            if entry is None:
                continue
            if first:
                timestamp = entry.get("timestamp")
                started = timestamp if isinstance(timestamp, str) else None
                first = False
            if entrypoint is None and isinstance(value := entry.get("entrypoint"), str):
                entrypoint = value
            kind = entry.get("type")
            if kind == "custom-title" and isinstance(value := entry.get("customTitle"), str):
                custom_title = value
            if kind != "user" or (message := _message(entry, seen)) is None:
                continue
            text, images, from_desk, _ = _prompt(_blocks(message))
            if text or images:
                if not prompts:
                    title = _one_line(text, 60) if text else "（图片）"
                prompts += 1
                desk |= from_desk
    if not prompts:
        return None
    updated = datetime.fromtimestamp(mtime_ns / 1_000_000_000).astimezone().isoformat(timespec="seconds")
    return {"id": path.stem, "title": title if custom_title is None else custom_title, "updated": updated,
            "started": started, "prompts": prompts, "entrypoint": entrypoint, "desk": desk}


def list_sessions(root: Path, limit: int = 30) -> list[dict]:
    """按最近修改时间列出含有学习者提问的会话。"""
    directory = transcripts_dir(root)
    if directory is None or limit <= 0:
        return []
    files = []
    for path in directory.glob("*.jsonl"):
        if not is_session_id(path.stem):
            continue
        try:
            info = path.stat()
        except OSError:
            continue
        if stat.S_ISREG(info.st_mode):
            files.append((info.st_mtime_ns, path, info.st_size))
    sessions = []
    for mtime, path, size in sorted(files, reverse=True):
        cached = _cache.get(path)
        if cached is not None and cached[:2] == (mtime, size):
            summary = cached[2]
        else:
            try:
                summary = _summary(path, mtime)
            except OSError:
                continue
            _cache[path] = mtime, size, summary
        if summary is not None:
            sessions.append(summary.copy())
            if len(sessions) >= limit:
                break
    return sessions


def _image_ids(root: Path, images: list[dict], labels: dict[int, str]) -> list[dict]:
    refs = []
    for index, source in enumerate(images, 1):
        try:
            data = base64.b64decode(source["data"], validate=True)
            name = desk_images.store(root, data, source["media_type"])
        except (ValueError, OSError):
            continue
        label = labels.get(index, "")
        refs.append({"id": name, **({"label": label} if label and label != "书桌上圈出的区域" else {})})
    return refs


def _item(kind: str, **fields) -> dict:
    return {"id": uuid.uuid4().hex[:10], "kind": kind, **fields}


def _user_items(root: Path, blocks: list[dict], tools: dict[str, dict]) -> Iterator[dict]:
    from .desk_chat import _clip, _result_text

    for block in blocks:
        if block.get("type") != "tool_result" or not isinstance(tool_id := block.get("tool_use_id"), str):
            continue
        item = tools.pop(tool_id, None)
        if item is not None:
            item["status"] = "error" if block.get("is_error") else "done"
            item["result"] = _clip(_result_text(block.get("content")))
    text, images, _, labels = _prompt(blocks)
    refs = _image_ids(root, images, labels)
    if text or refs:
        yield _item("user", text=text, **({"images": refs} if refs else {}))
    if any(_text(block).lstrip().startswith(_INTERRUPTS) for block in blocks):
        yield _item("notice", tone="info", text="已停止。")


def _assistant_items(root: Path, message: dict, tools: dict[str, dict]) -> Iterator[dict]:
    from .desk_chat import _preview, tool_label

    for block in _blocks(message):
        if (text := _text(block)).strip():
            if message.get("model") == "<synthetic>":
                yield _item("notice", tone="error", text=text)
            else:
                yield _item("assistant", text=text)
        elif block.get("type") == "tool_use" and isinstance(name := block.get("name"), str) and name:
            args = block.get("input") or {}
            item = _item("tool", name=name, label=tool_label(name, args, root), input=_preview(args), status="stopped")
            if isinstance(tool_id := block.get("id"), str) and tool_id:
                tools[tool_id] = item
            yield item


def load_items(root: Path, session_id: str) -> list[dict]:
    """还原历史侧栏条目，并把提问里的附图放入本地图片目录。"""
    from . import desk_chat

    directory = transcripts_dir(root)
    if directory is None or not is_session_id(session_id):
        raise KeyError(session_id)
    transcript = directory / f"{session_id}.jsonl"
    if not transcript.is_file():
        raise KeyError(session_id)
    try:
        stream = transcript.open("rb")
    except (FileNotFoundError, IsADirectoryError, NotADirectoryError) as exc:
        raise KeyError(session_id) from exc

    items: deque[dict] = deque(maxlen=desk_chat.MAX_ITEMS)
    seen: set[str] = set()
    tools: dict[str, dict] = {}

    with stream:
        for line in stream:
            entry = _entry(line)
            if entry is None or (kind := entry.get("type")) not in ("user", "assistant"):
                continue
            message = _message(entry, seen)
            if message is None:
                continue
            if kind == "user":
                items.extend(_user_items(root, _blocks(message), tools))
            else:
                items.extend(_assistant_items(root, message, tools))
    return list(items)
