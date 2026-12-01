"""Tracks reuse course outlines and progress, with stations added as learning unfolds."""

from __future__ import annotations

from contextlib import ExitStack, nullcontext, suppress
from pathlib import Path

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import context, course, nodes, notes, paths, schemas, store

_STATION_FIELDS = {"title", "objectives", "concepts", "question"}


def _validate(name: str, data: dict) -> None:
    errors = schemas.validate_state(name, data)
    if errors:
        raise ToolError(f"支线的 {name} 格式无效，未保存：" + "；".join(errors))


def _stations(value: list[str | dict], title: str, existing: list[dict]) -> list[dict]:
    if not isinstance(value, list):
        raise ToolError("站点须为列表，每项为标题或 {title, objectives?, concepts?, question?}。")
    occupied = {unit["id"] for unit in existing}
    number = len(existing)
    result = []
    for station in value:
        if isinstance(station, str):
            station = {"title": station}
        if not isinstance(station, dict) or station.keys() - _STATION_FIELDS:
            raise ToolError("每个站点须为标题或 {title, objectives?, concepts?, question?}。")
        name = station.get("title")
        if not isinstance(name, str) or not name.strip():
            raise ToolError("每个站点的 title 须为非空文本。")
        number += 1
        while f"s{number}" in occupied:
            number += 1  # A vault may have edited the outline independently of this tool.
        result.append({"id": f"s{number}", **station, "chapter": title})
    return result


def _fragment(study: context.Study, id: str) -> nodes.Node:
    fragment = next((node for node in nodes._fragments(study) if node.id == id), None)
    if fragment is None:
        raise ToolError(f"找不到起点碎片 {id!r}；请用 nodes 查看碎片 id。")
    return fragment


def _branch_text(fragment: nodes.Node, id: str, text: str) -> str:
    fields, _, _ = notes._parse(text)
    branches = fields.get("branches", [])
    if not isinstance(branches, list) or any(not isinstance(branch, str) for branch in branches):
        raise ToolError(f"碎片 {fragment.id!r} 的 branches 须为支线 id 列表。")
    unique = list(dict.fromkeys([*branches, id]))
    if unique == branches:
        return text
    fields["branches"] = unique
    return notes._replace_frontmatter(text, fields)


def _write_state(writes: dict[Path, str]) -> None:
    """Write under the caller's locks and restore completed writes if a later write fails."""
    with ExitStack() as rollback:
        for path, content in writes.items():
            previous = store.read_text(path) if path.exists() else None
            store.atomic_write_text(path, content)
            if previous is None:
                rollback.callback(path.unlink)
            else:
                rollback.callback(store.atomic_write_text, path, previous)
        rollback.pop_all()


def _check_origin(study: context.Study, id: str, origin: dict | None) -> str | None:
    if origin is None:
        return None
    if "fragment" in origin:
        fragment = _fragment(study, origin["fragment"])
        _branch_text(fragment, id, store.read_text(fragment.path))
        return fragment.id
    course.find_unit(study.course(origin["course"]), origin["unit"])
    return None


def track_create(id: str, title: str, goal: str, stations: list[str | dict], origin: dict | None = None) -> dict:
    """创建并切换到支线。建议从 3–5 个站点开始，允许 1–8 个。"""
    study = context.get_study()
    if isinstance(id, str) and id in context.RESERVED_IDS:
        raise ToolError(f"课程 id {id!r} 为系统保留；请换一个 id。")
    if not isinstance(title, str) or not title.strip():
        raise ToolError("支线的 title 须为非空文本。")
    if not isinstance(stations, list) or not 1 <= len(stations) <= 8:
        raise ToolError("创建支线时须指定 1–8 个站点。")
    meta = {"v": 1, "id": id, "title": title, "kind": "track", "materials": [], "goal": goal,
            "status": "active", "created": paths.now().date().isoformat()}
    if origin is not None:
        meta["origin"] = origin
    _validate("course", meta)
    units = _stations(stations, title, [])
    outline = {"v": 1, "course": id, "units": units}
    progress = {"v": 1, "bookmark": None, "units": {unit["id"]: {"state": "ready"} for unit in units}}
    _validate("outline", outline)
    _validate("progress", progress)
    fragment_id = _check_origin(study, id, origin)
    selected = context.Course(study, id)
    exists = f"课程 {id!r} 已存在；请换一个 id，或用 course_open(course={id!r}) 打开。"
    if selected.course_yaml.exists():
        raise ToolError(exists)
    with store.file_lock(selected.course_yaml):
        if selected.course_yaml.exists():
            raise ToolError(exists)
        with store.file_lock(selected.outline_yaml), store.file_lock(selected.progress_json), (
            nodes._lock(study) if fragment_id is not None else nullcontext()
        ):
            writes = {selected.outline_yaml: store.dumps_yaml(outline),
                      selected.progress_json: store.dumps_json(progress)}
            fragment = _fragment(study, fragment_id) if fragment_id is not None else None
            if fragment is not None:
                previous = store.read_text(fragment.path)
                backlink = _branch_text(fragment, id, previous)
                if backlink != previous:
                    writes[fragment.path] = backlink
            writes[selected.course_yaml] = store.dumps_yaml(meta)
            _write_state(writes)
            if fragment is not None and fragment.path in writes:
                notes._CACHE.pop(fragment.path, None)
    study.set_active(id)
    url = None
    with suppress(Exception):
        from .viewer_http import viewer_url
        url = viewer_url(selected)
    result = {"course": id, "title": title, "units": course.get_units(selected), "url": url}
    return notes.refresh_pages(result, study, (id,))


def track_update(track: str | None = None, add: list[str | dict] | None = None, status: str | None = None,
                 goal: str | None = None, title: str | None = None, promote: bool = False) -> dict:
    """为支线追加站点、修改状态和目标，或在挂载教材后升为主线课程。"""
    selected = context.get_course(track)
    with store.file_lock(selected.course_yaml), store.file_lock(selected.outline_yaml), store.file_lock(selected.progress_json):
        meta = selected.meta()
        if meta.get("kind") != "track":
            raise ToolError(f"课程 {selected.id!r} 不是支线；请用 track 参数选择支线。")
        if title is not None and (not isinstance(title, str) or not title.strip()):
            raise ToolError("支线的 title 须为非空文本。")
        updates = {key: value for key, value in (("status", status), ("goal", goal), ("title", title))
                   if value is not None}
        if promote:
            if not meta.get("materials"):
                raise ToolError("升级为课程前，请先用 source_attach 挂载一本教材。")
            updates.update(kind="course", promoted=paths.now().date().isoformat())
        meta.update(updates)
        _validate("course", meta)
        outline = selected.outline()
        if outline is None:
            raise ToolError("支线大纲缺失；请先修复 outline.yaml。")
        units = outline["units"]
        appended = [] if add is None else _stations(add, meta["title"], units)
        if appended and len(units) + len(appended) > 40:
            raise ToolError("一条支线最多有 40 个站点。")
        if title is not None:
            for unit in units:
                unit["chapter"] = title
        units.extend(appended)
        _validate("outline", outline)
        writes = {}
        if appended:
            progress = selected.progress()
            progress.setdefault("units", {}).update({unit["id"]: {"state": "ready"} for unit in appended})
            _validate("progress", progress)
            writes[selected.progress_json] = store.dumps_json(progress)
        if appended or title is not None:
            writes[selected.outline_yaml] = store.dumps_yaml(outline)
        if updates:
            writes[selected.course_yaml] = store.dumps_yaml(meta)
        _write_state(writes)
        result = {"course": selected.id, "kind": meta["kind"], "status": meta.get("status", "active"),
                  "goal": meta.get("goal"), "units": course.get_units(selected)}
    return notes.refresh_pages(result, selected.study, (selected.id,))


def register(mcp: MCPServer) -> None:
    mcp.tool()(track_create)
    mcp.tool()(track_update)
