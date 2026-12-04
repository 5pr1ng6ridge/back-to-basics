"""Vault-specific tutor prompts and teaching modes layered over harness defaults."""

from __future__ import annotations

import re
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from . import paths, store

LIMITS = {"main": 8000, "prompt": 6000, "name": 20, "hint": 60}
_MODE_FIELDS = ("name", "hint", "prompt")
_SUMMARY_FIELDS = ("id", "name", "hint")
_FRONT = re.compile(r"\A\ufeff?---[^\S\n]*\n(.*?)^---[^\S\n]*(?:\n|$)", re.M | re.S)


def _lf(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _text(text, field: str, label: str, *, required: bool = False, single_line: bool = False) -> str:
    if not isinstance(text, str):
        raise ValueError(f"{label}必须是文本。")
    try:
        text.encode("utf-8")
    except UnicodeError as exc:
        raise ValueError(f"{label}包含无效字符。") from exc
    text = _lf(text)
    if required and not text.strip():
        raise ValueError(f"{label}不能为空。")
    if single_line and "\n" in text:
        raise ValueError(f"{label}不能换行。")
    if len(text) > LIMITS[field]:
        raise ValueError(f"{label}最多 {LIMITS[field]} 字。")
    return text.strip() if single_line else text


def _mode_text(name, hint, prompt) -> dict:
    return {"name": _text(name, "name", "模式名称", required=True, single_line=True),
            "hint": _text(hint, "hint", "模式提示", single_line=True),
            "prompt": _text(prompt, "prompt", "模式规则", required=True)}


def _path(root: Path) -> Path:
    return root / paths.STUDY_DIRNAME / "teaching.json"


def _state(root: Path, *, writing: bool = False) -> dict:
    try:
        data = store.read_json(_path(root), {"v": 1})
        if isinstance(data, dict) and type(data.get("v")) is int and data["v"] == 1:
            return data
        raise ValueError("未知的教学设置格式。")
    except (OSError, ValueError, RecursionError) as exc:
        if writing:
            raise ValueError("无法读取 .study/teaching.json，请修复这个文件后再保存。") from exc
        return {"v": 1}


@contextmanager
def _edit(root: Path):
    path = _path(root)
    with store.file_lock(path):
        data = _state(root, writing=True)
        yield data
        store.write_json(path, data)


def _mapping(value) -> dict:
    return value if isinstance(value, dict) else {}


def _main_default() -> str:
    return _lf(store.read_text(paths.HARNESS_DIR / "prompts" / "main.md"))


def _main(data: dict) -> str | None:
    try:
        return _text(data.get("main"), "main", "教学守则", required=True)
    except ValueError:
        return None


def main_prompt(root: Path) -> str:
    return _main(_state(root)) or _main_default()


def _builtins() -> dict:
    def order(path):
        return {"interactive": 0, "lecture": 1}.get(path.stem, 2), path.name

    defaults = {}
    for path in sorted((paths.HARNESS_DIR / "prompts" / "modes").glob("*.md"), key=order):
        text = _lf(store.read_text(path))
        front = _FRONT.match(text)
        fields = store.loads_yaml(front[1]) if front else {}
        defaults[path.stem] = {"name": fields.get("name", path.stem), "hint": fields.get("hint", ""),
                               "prompt": text[front.end():] if front else text}
    return defaults


def _modes(data: dict, defaults: dict) -> dict:
    overrides = {}
    for mode_id, mode in _mapping(data.get("modes")).items():
        try:
            fields = _mapping(mode)
            overrides[mode_id] = _mode_text(*(fields.get(key) for key in _MODE_FIELDS))
        except ValueError:
            continue
    result = {mode_id: {"id": mode_id, **overrides.get(mode_id, fields), "builtin": True,
                        "edited": mode_id in overrides and overrides[mode_id] != fields}
              for mode_id, fields in defaults.items()}
    result.update({mode_id: {"id": mode_id, **fields, "builtin": False, "edited": False}
                   for mode_id, fields in overrides.items() if mode_id not in defaults})
    return result


def modes(root: Path) -> list[dict]:
    return list(_modes(_state(root), _builtins()).values())


def mode_summaries(modes: list[dict]) -> list[dict]:
    return [{key: mode[key] for key in _SUMMARY_FIELDS} for mode in modes]


def _default(data: dict, available: dict) -> str:
    mode_id = data.get("default")
    return mode_id if isinstance(mode_id, str) and mode_id in available else "interactive"


def course_selection(root: Path, course_id: str) -> tuple[dict, list[dict]]:
    data = _state(root)
    available = _modes(data, _builtins())
    selected = _mapping(data.get("courses")).get(course_id)
    if not isinstance(selected, str) or selected not in available:
        selected = _default(data, available)
    return available[selected], list(available.values())


def course_mode(root: Path, course_id: str) -> dict:
    return course_selection(root, course_id)[0]


def settings(root: Path) -> dict:
    data = _state(root)
    default_main = _main_default()
    main = _main(data) or default_main
    available = _modes(data, _builtins())
    return {"main": {"text": main, "edited": main != default_main}, "default": _default(data, available),
            "modes": list(available.values()), "limits": LIMITS.copy()}


def set_main(root: Path, text: str | None) -> None:
    text = "" if text is None or isinstance(text, str) and not text.strip() else _text(text, "main", "教学守则")
    with _edit(root) as data:
        if not text or text == _main_default():
            data.pop("main", None)
        else:
            data["main"] = text


def _known(available: dict, mode_id: str) -> None:
    if not isinstance(mode_id, str) or mode_id not in available:
        raise KeyError(mode_id)


def save_mode(root: Path, id: str | None, name: str, hint: str, prompt: str) -> dict:
    with _edit(root) as data:
        defaults = _builtins()
        available = _modes(data, defaults)
        if id is not None:
            _known(available, id)
        fields = _mode_text(name, hint, prompt)
        if any(row["name"] == fields["name"] and mode_id != id for mode_id, row in available.items()):
            raise ValueError("已有同名的授课模式。")
        stored = _mapping(data.get("modes"))
        if id is None:
            id = f"m-{uuid4().hex[:8]}"
            while id in available or id in stored:
                id = f"m-{uuid4().hex[:8]}"
        if fields == defaults.get(id):
            stored.pop(id, None)
        else:
            stored[id] = fields
        data["modes"] = stored
    return {"id": id, **fields, "builtin": id in defaults, "edited": id in defaults and id in stored}


def remove_mode(root: Path, id: str) -> None:
    with _edit(root) as data:
        defaults = _builtins()
        _known(_modes(data, defaults), id)
        _mapping(data.get("modes")).pop(id, None)
        if id not in defaults:
            if data.get("default") == id:
                data.pop("default")
            if isinstance(data.get("courses"), dict):
                data["courses"] = {course: mode for course, mode in data["courses"].items() if mode != id}


def set_default(root: Path, id: str) -> None:
    with _edit(root) as data:
        _known(_modes(data, _builtins()), id)
        data["default"] = id


def set_course_mode(root: Path, course_id: str, id: str) -> None:
    with _edit(root) as data:
        _known(_modes(data, _builtins()), id)
        courses = _mapping(data.get("courses"))
        courses[course_id] = id
        data["courses"] = courses


def teaching_mode(mode: str | None = None, course: str | None = None) -> dict:
    """查看教学守则与本课程的授课模式，或用模式 id 或名称切换。"""
    from mcp.server.mcpserver.exceptions import ToolError

    from . import context

    selected = context.get_course(course)
    root = selected.study.root
    current, available = course_selection(root, selected.id)
    if mode is not None:
        by_id = {row["id"]: row for row in available}
        target = by_id.get(mode) or next((row for row in available if row["name"] == mode), None)
        try:
            if target is None:
                raise KeyError(mode)
            set_course_mode(root, selected.id, target["id"])
        except KeyError as exc:
            options = "、".join(f"{row['name']}（{row['id']}）" for row in modes(root))
            raise ToolError(f"找不到授课模式 {mode!r}。可选：{options}。") from exc
        except (ValueError, TimeoutError) as exc:
            raise ToolError(str(exc)) from exc
        current, available = course_selection(root, selected.id)
    result = {"course": selected.id, "mode": current["id"], "name": current["name"], "prompt": current["prompt"],
              "modes": mode_summaries(available)}
    if mode is None:
        result["main"] = main_prompt(root)
    return result


def register(mcp) -> None:
    mcp.tool()(teaching_mode)
