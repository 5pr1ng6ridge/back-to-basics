"""Per-course formula shortcut keys (course.yaml `math_keys`) for the desk's answer boxes and sidebar.

Each key is {tex, insert?, label?}: `tex` is what the button shows (KaTeX), `insert` is the LaTeX typed into
the box, where `#` marks a slot (the selection fills the first one, the caret goes to the next). Without
`insert` the button types `tex`; without `label` its tooltip is the TeX itself. No keys means the desk's
built-in general set.
"""

from __future__ import annotations

from mcp.server.mcpserver.exceptions import ToolError

from . import context, schemas, store
from .context import Course

MAX_KEYS = 24
LIMITS = {"tex": 120, "insert": 160, "label": 16}


def clean(keys) -> list[dict] | None:
    """Validated, de-duplicated keys; None or an empty list means "use the built-in set"."""
    if keys is None:
        return None
    if not isinstance(keys, list):
        raise ValueError("math_keys 须为列表，每项形如 {tex, insert?, label?}；恢复默认请传 null。")
    if len(keys) > MAX_KEYS:
        raise ValueError(f"公式快捷键最多 {MAX_KEYS} 个，现在有 {len(keys)} 个；挑最常用的。")
    result, seen = [], set()
    for i, key in enumerate(keys, 1):
        if isinstance(key, str):
            key = {"tex": key}
        if not isinstance(key, dict) or set(key) - set(LIMITS):
            raise ValueError(f"第 {i} 个快捷键须为 {{tex, insert?, label?}}。")
        item = {}
        for field, limit in LIMITS.items():
            value = key.get(field)
            if value is None or (field != "tex" and isinstance(value, str) and not value.strip()):
                continue
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"第 {i} 个快捷键的 {field} 须为非空文本。")
            value = value.strip() if field != "insert" else value.strip("\r\n")
            if len(value) > limit:
                raise ValueError(f"第 {i} 个快捷键的 {field} 超过 {limit} 个字符。")
            if field != "label" and "$" in value:
                raise ValueError(f"第 {i} 个快捷键不要写 $：按钮会自动把它放进公式里。")
            item[field] = value
        if "tex" not in item:
            raise ValueError(f"第 {i} 个快捷键缺少 tex。")
        if item.get("insert") == item["tex"]:
            del item["insert"]
        typed = item.get("insert", item["tex"])
        if typed not in seen:
            seen.add(typed)
            result.append(item)
    return result or None


def read(course: Course) -> list[dict] | None:
    """The course's keys, or None for the built-in set (also when the file holds something invalid)."""
    meta = store.read_yaml(course.course_yaml, {}) or {}
    try:
        return clean(meta.get("math_keys"))
    except ValueError:
        return None


def save(course: Course, keys) -> list[dict] | None:
    keys = clean(keys)
    with store.file_lock(course.course_yaml):
        meta = store.read_yaml(course.course_yaml, {}) or {}
        if not meta:
            raise ValueError("找不到课程配置 course.yaml。")
        if keys is None:
            meta.pop("math_keys", None)
        else:
            meta["math_keys"] = keys
        errors = schemas.validate_state("course", meta)
        if errors:
            raise ValueError("；".join(errors))
        store.write_yaml(course.course_yaml, meta)
    return keys


def math_keys_set(keys: list[dict | str] | None = None, course: str | None = None) -> dict:
    """设置课程的公式快捷栏（书桌答题框和侧栏消息框上方的按钮）。keys 每项 {tex, insert?, label?}：tex 是按钮上显示的
    LaTeX，insert 是点按时输入的 LaTeX（# 标出待填的空，省略时同 tex），label 是简短中文名；只有 tex 时可直接写字符串。不写 $。
    按课程内容挑 8–16 个最常用、手打最麻烦的记号，常用的排前面；keys=null 恢复书桌自带的通用快捷栏。"""
    selected = context.get_course(course)
    try:
        saved = save(selected, keys)
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    except TimeoutError as exc:
        raise ToolError("课程配置正在被另一个操作写入，请稍后重试。") from exc
    return {"course": selected.id, "math_keys": saved, "builtin": saved is None,
            "note": "书桌刷新后生效；学习者也可以在书桌「设置 → 公式快捷栏」里自己改。"}


def register(mcp) -> None:
    mcp.tool()(math_keys_set)
