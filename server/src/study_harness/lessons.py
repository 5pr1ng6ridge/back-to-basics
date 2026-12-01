"""课件保存与答案键校验。"""

from __future__ import annotations

from mcp.server.mcpserver.exceptions import ToolError

from . import context, lint, notes, schemas, store


def _compatible(widget_type: str, widget: dict, key_kind: str) -> bool:
    if widget_type == "quiz":
        return key_kind == widget.get("kind")
    if widget_type == "predict":
        return widget.get("kind") != "text" and key_kind in {"predict", widget.get("kind")}
    return widget_type == "lincomb2d" and key_kind == "vector"


def lesson_save(unit: str, markdown: str, keys: dict | None = None, mode: str = "replace") -> dict:
    """保存单元课件；replace 替换正文，append 追加正文，keys 按组件 id 合并；校验失败不写入。"""
    course = context.get_course()
    lint._unit(course, unit)
    if mode not in {"replace", "append"}:
        raise ToolError("mode 只能是 replace 或 append。")
    with store.file_lock(course.lesson_md(unit)):
        md = markdown
        if mode == "append":
            existing = store.read_text(course.lesson_md(unit), "")
            md = existing + "\n\n" + markdown if existing else markdown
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
        store.atomic_write_text(course.lesson_md(unit), md)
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
    """读取单元课件、答案键、阅读器地址和修改时间；答案键仅供代理使用。"""
    course = context.get_course()
    lint._unit(course, unit)
    path = course.lesson_md(unit)
    if not path.is_file():
        raise ToolError(f"单元 {unit!r} 还没有课件，请先调用 lesson_save。")
    from . import viewer_http
    res = {
        "md": store.read_text(path),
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
