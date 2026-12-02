"""课件保存与答案键校验。"""

from __future__ import annotations

import re
from collections.abc import Iterator

from mcp.server.mcpserver.exceptions import ToolError

from . import context, lint, notes, schemas, store


def _compatible(widget_type: str, widget: dict, key_kind: str) -> bool:
    if widget_type == "quiz":
        return key_kind == widget.get("kind")
    if widget_type == "predict":
        return widget.get("kind") != "text" and key_kind in {"predict", widget.get("kind")}
    return widget_type == "lincomb2d" and key_kind == "vector"


_HEADING = re.compile(r"(?:^|(?<=\r))(#{1,2}) ([^\r\n]*)", re.MULTILINE)
_NEWLINE = re.compile(r"\r\n?|\n")


def _headings(md: str) -> Iterator[tuple[int, str, str]]:
    """返回代码围栏外的一、二级标题的位置、级别和原文。"""
    fences = iter(lint._fences(md))
    fence = next(fences, None)
    for heading in _HEADING.finditer(md):
        start = heading.start()
        while fence is not None and fence.end <= start:
            fence = next(fences, None)
        if fence is None or start < fence.start:
            yield start, heading[1], heading[2].strip()


def _trim_section_end(md: str) -> str:
    # Keep trailing spaces on the last content line, which can encode a Markdown line break.
    newline = _NEWLINE.search(md, len(md.rstrip(" \t\r\n")))
    return md[:newline.start()] if newline else md


def _replace_section(existing: str, markdown: str, section: str) -> str:
    headings = list(_headings(existing))
    matches = [i for i, (_, level, title) in enumerate(headings) if level == "##" and title == section]
    if not matches:
        available = "、".join(title for _, level, title in headings if level == "##") or "无"
        raise ToolError(f"找不到小节 {section!r}。现有 ## 标题：{available}。")
    if len(matches) > 1:
        raise ToolError(f"小节标题 {section!r} 出现多次，无法确定要替换的小节。")
    if not markdown.startswith("## "):
        raise ToolError("markdown 必须以 ## 小节标题开头。")

    index = matches[0]
    start = headings[index][0]
    end = headings[index + 1][0] if index + 1 < len(headings) else len(existing)
    newline = _NEWLINE.search(existing)
    gap = (newline[0] if newline else "\n") * 2
    if end < len(existing):
        markdown = _trim_section_end(markdown) + gap + existing[end:]
    before = existing[:start]
    if before.strip():
        before = _trim_section_end(before) + gap
    return before + markdown


def lesson_save(unit: str, markdown: str, keys: dict | None = None, mode: str = "replace",
                section: str | None = None) -> dict:
    """保存单元课件。replace 替换正文，append 追加正文，section 改写或在其后插入某个 `##` 小节。keys 按组件 id 合并。"""
    course = context.get_course()
    lint._unit(course, unit)
    if mode not in {"replace", "append", "section"}:
        raise ToolError("mode 只能是 replace、append 或 section。")
    if mode == "section":
        section_title = (section or "").strip().lstrip("#").strip()
        if not section_title:
            raise ToolError("section 模式需要指定现有的 ## 小节标题。")
    path = course.lesson_md(unit)
    with store.file_lock(path):
        md = markdown
        if mode == "append":
            existing = store.read_text(path, "")
            md = existing + "\n\n" + markdown if existing else markdown
        elif mode == "section":
            try:
                existing = store.read_text(path)
            except FileNotFoundError:
                raise ToolError(f"单元 {unit!r} 还没有课件，请先调用 lesson_save。") from None
            md = _replace_section(existing, markdown, section_title)
        result = lint.lint_markdown(course, md, unit=unit)
        errors, warnings = result["errors"], result["warnings"]
        key_doc = store.read_json(course.lesson_keys(unit), {"v": 1, "unit": unit, "items": {}})
        if not isinstance(key_doc, dict) or not isinstance(key_doc.get("items"), dict):
            errors.append("L1: 已存答案键格式错误，请修复后重试。")
            key_doc = {"v": 1, "unit": unit, "items": {}}
        else:
            key_doc = {**key_doc, "items": dict(key_doc["items"])}
        if keys is not None:
            if not isinstance(keys, dict):
                errors.append("L1: keys 必须是组件 id 到答案键的对象，或包含 items 的对象。")
            else:
                updates = keys.get("items", keys)
                if not isinstance(updates, dict):
                    errors.append("L1: keys.items 必须是对象。")
                else:
                    key_doc["items"].update(updates)
        errors.extend(f"L1: 答案键不符合 schema：{e}" for e in schemas.validate_state("keys", key_doc))
        widgets = {}
        for widget_type, obj, _, line in lint.extract_widgets(md):
            if obj and isinstance(obj.get("id"), str):
                widgets[obj["id"]] = (widget_type, obj, line)
                if widget_type == "quiz" and obj.get("kind") != "text" and obj["id"] not in key_doc["items"]:
                    errors.append(f"L{line}: quiz 组件 {obj['id']!r} 缺少 keys.items 中的答案键。")
        for wid, key in key_doc["items"].items():
            if wid not in widgets:
                warnings.append(f"L1: 答案键 {wid!r} 未引用现有组件 id。")
            elif isinstance(key, dict):
                widget_type, obj, line = widgets[wid]
                if not _compatible(widget_type, obj, key.get("kind")):
                    errors.append(f"L{line}: 答案键 {wid!r} 的 kind 与组件类型不兼容。")
        if errors:
            return {"ok": False, "errors": errors, "warnings": warnings}
        store.atomic_write_text(path, md)
        store.write_json(course.lesson_keys(unit), key_doc)
    try:
        from . import course as course_module
    except ImportError:
        course_module = None
    if course_module is not None and course.progress().get("units", {}).get(unit, {}).get("state") != "done":
        course_module.update_progress(course, unit, state="active")
    from . import viewer_http
    result = {"ok": True, "errors": [], "warnings": warnings, "url": None, "chars": len(md)}
    try:
        viewer_http.ensure_viewer(course)
        result["url"] = viewer_http.viewer_url(course, unit)
        if hasattr(viewer_http, "viewer_lan_urls"):
            lan_urls = viewer_http.viewer_lan_urls(course, unit)
            if lan_urls:
                result["lan_urls"] = lan_urls
    except Exception as exc:
        result["viewer_error"] = f"课件已保存，但阅读器未启动：{exc}"
    return notes.refresh_pages(result, course.study, (course.id,))


def lesson_get(unit: str) -> dict:
    """读取单元课件、小节标题、答案键、阅读器地址和修改时间。答案键仅供代理使用。"""
    course = context.get_course()
    lint._unit(course, unit)
    path = course.lesson_md(unit)
    if not path.is_file():
        raise ToolError(f"单元 {unit!r} 还没有课件，请先调用 lesson_save。")
    from . import viewer_http
    md = store.read_text(path)
    res = {
        "md": md,
        "sections": [title for _, level, title in _headings(md) if level == "##"],
        "keys": store.read_json(course.lesson_keys(unit), {"v": 1, "unit": unit, "items": {}}),
        "url": viewer_http.viewer_url(course, unit),
        "mtime": path.stat().st_mtime,
    }
    if hasattr(viewer_http, "viewer_lan_urls"):
        lan_urls = viewer_http.viewer_lan_urls(course, unit)
        if lan_urls:
            res["lan_urls"] = lan_urls
    return res


def register(mcp) -> None:
    mcp.tool()(lesson_save)
    mcp.tool()(lesson_get)
