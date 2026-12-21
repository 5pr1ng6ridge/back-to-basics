"""Vault setup, course outlines and progress state transitions."""

from __future__ import annotations

from collections import Counter, deque
from pathlib import Path

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import context, labels, mathkeys, notes, paths, schemas, store, teaching
from .context import Course


def vault_init(root: str) -> dict:
    """初始化 Obsidian 学习库并打开；复制默认模板、创建配置目录，已有文件一律保留。"""
    target = paths.to_native(root).resolve()
    target.mkdir(parents=True, exist_ok=True)
    config = store.read_yaml(target / ".study" / "vault.yaml", {}) or {}
    created, skipped = [], []
    for source in sorted((paths.TEMPLATES_DIR / "vault").rglob("*")):
        if not source.is_file():
            continue
        relative = source.relative_to(paths.TEMPLATES_DIR / "vault")
        if relative.as_posix() == "学习首页.md" and config:
            relative = Path(config.get("home", "00-home.md"))
        destination = target / relative
        if not destination.resolve().is_relative_to(target):
            raise ToolError("首页路径须位于学习库内。")
        if destination.exists():
            skipped.append(relative.as_posix())
        else:
            store.atomic_write_text(destination, store.read_text(source))
            created.append(relative.as_posix())
    study = context.open_root(target)
    for folder in set(study.vault_config().get("folders", {}).values()):
        directory = (target / folder).resolve()
        if not directory.is_relative_to(target):
            raise ToolError("vault.yaml 的 folders 须使用学习库内的相对目录；请修正后重试 vault_init。")
        if not directory.exists():
            directory.mkdir(parents=True, exist_ok=True)
            created.append(directory.relative_to(target).as_posix() + "/")
    return {"root": paths.posix(target), "created": created, "skipped": skipped}


def course_create(id: str, title: str, rigor: str = "undergrad", language: str = "zh") -> dict:
    """在当前学习库创建并激活课程；id 使用小写字母、数字、连字符；rigor 为 intuition/undergrad/rigorous。"""
    study = context.get_study()
    if isinstance(id, str) and id in context.RESERVED_IDS:
        raise ToolError(f"课程 id {id!r} 为系统保留；请换一个 id。")
    meta = {"v": 1, "id": id, "title": title, "kind": "course", "language": language, "rigor": rigor,
            "materials": [], "created": paths.now().date().isoformat()}
    errors = schemas.validate_state("course", meta)
    if errors:
        raise ToolError("课程参数无效；请修正后重试 course_create：" + "; ".join(errors))
    course = Course(study, id)
    with store.file_lock(course.course_yaml):
        if course.course_yaml.exists():
            raise ToolError(f"课程 {id!r} 已存在；请用 course_open(course={id!r}) 打开，或换一个 id。")
        store.write_yaml(course.course_yaml, meta)
        store.write_json(course.progress_json, {"v": 1, "bookmark": None, "units": {}})
    study.set_active(id)
    return notes.refresh_pages({"root": paths.posix(study.root), "course": meta}, study, (id,))


def course_open(root: str | None = None, course: str | None = None) -> dict:
    """打开学习库 root，并可选择活动课程 course；省略参数时使用当前学习库和课程。"""
    study = context.open_root(root) if root is not None else context.get_study()
    if course is not None:
        study.course(course)
        study.set_active(course)
    result = _course_get(study.course())
    if context.claim_initial_home_refresh(study, opened=True):
        notes.refresh_pages(result, study)
    return result


def unit_reference(study: context.Study, course_id: str, unit: str | None) -> dict:
    """Keep the stored identifiers even if their target has since gone away."""
    reference = {"course": course_id, "unit": unit, "course_title": None, "title": None}
    try:
        course = study.course(course_id)
        reference["course_title"] = course.meta().get("title")
        if unit is not None:
            reference["title"] = find_unit(course, unit).get("title")
    except ToolError:
        pass
    return reference


def track_fields(study: context.Study, meta: dict, fragment_titles: dict | None = None) -> dict:
    origin = meta.get("origin")
    if not isinstance(origin, dict):
        origin = {}
    reference = None
    fragment, cid, unit = origin.get("fragment"), origin.get("course"), origin.get("unit")
    if isinstance(fragment, str):
        if fragment_titles is None:
            from .nodes import _fragments
            fragment_titles = {node.id: node.title for node in _fragments(study)}
        reference = {"type": "fragment", "id": fragment, "title": fragment_titles.get(fragment)}
    elif isinstance(cid, str) and cid and isinstance(unit, str):
        reference = {"type": "unit", **unit_reference(study, cid, unit)}
    if reference is not None and "quote" in origin:
        reference["quote"] = origin["quote"]
    return {"goal": meta.get("goal"), "status": meta.get("status", "active"), "origin": reference}


def course_summaries(study) -> list[dict]:
    """One compact row per course or track for course_list and both home pages."""
    rows = []
    fragment_titles = None
    for cid in study.course_ids():
        course = Course(study, cid)
        meta = store.read_yaml(course.course_yaml, {}) or {}
        try:
            units = get_units(course)
        except Exception:
            units = []  # course_get reports invalid state files.
        try:
            from . import attempts
            pending = attempts.pending_count(course)
        except Exception:
            pending = 0
        ready = next((u for u in units if u["state"] == "ready"), None)
        row = {
            "id": cid, "title": meta.get("title", cid), "kind": meta.get("kind", "course"),
            "units_total": len(units), "units_done": sum(u["state"] == "done" for u in units),
            "bookmark": course.progress().get("bookmark"),
            "next_ready": {"id": ready["id"], "title": ready["title"]} if ready else None,
            "pending": pending,
        }
        if row["kind"] == "track":
            origin = meta.get("origin")
            if fragment_titles is None and isinstance(origin, dict) and isinstance(origin.get("fragment"), str):
                from .nodes import _fragments
                fragment_titles = {node.id: node.title for node in _fragments(study)}
            row.update(track_fields(study, meta, fragment_titles), created=meta.get("created"))
        rows.append(row)
    return rows


def course_list() -> dict:
    """列出学习库的全部课程和支线、进度、书签和下一可学单元；current 是本对话课程。"""
    study = context.get_study()
    result = {"last": study.last_id(), "current": study.active_id(), "courses": course_summaries(study)}
    if context.claim_initial_home_refresh(study):
        notes.refresh_pages(result, study)
    return result


def _satisfied(units: list[dict], states: dict) -> set[str]:
    return {u["id"] for u in units if u.get("mode") == "skip"
            or states.get(u["id"], {}).get("state") == "done"}


def get_units(course: Course) -> list[dict]:
    """Return outline units merged with compact progress and lesson availability."""
    units = (course.outline() or {}).get("units", [])
    progress = course.progress().get("units", {})
    satisfied = _satisfied(units, progress)
    result = []
    for unit in units:
        state = progress.get(unit["id"], {}).get("state")
        if state is None or state == "locked":
            state = "ready" if all(p in satisfied for p in unit.get("prereqs", [])) else "locked"
        item = {"id": unit["id"], "title": unit["title"], "chapter": unit.get("chapter"),
                "mode": unit.get("mode", "learn"), "state": state,
                "has_lesson": course.lesson_md(unit["id"]).is_file()}
        if "pages" in unit:
            item["pages"] = unit["pages"]
        result.append(item)
    return result


def find_unit(course: Course, unit: str) -> dict:
    """Return an outline unit or an actionable tool error."""
    for item in (course.outline() or {}).get("units", []):
        if item["id"] == unit:
            return item
    raise ToolError(f"大纲中没有单元 {unit!r}；请先用 outline_get 查看单元或用 outline_save 保存大纲。")


def course_get(course: str | None = None) -> dict:
    """返回课程材料、单元进度、书签、待复习/待判题数和查看器地址；附状态文件校验错误。"""
    selected = context.get_course(course)
    result = _course_get(selected)
    if context.claim_initial_home_refresh(selected.study):
        notes.refresh_pages(result, selected.study)
    return result


def _course_get(selected: Course) -> dict:
    invalid = []
    loaded = {}
    files = [(selected.course_yaml, "course", "yaml"), (selected.outline_yaml, "outline", "yaml"),
             (selected.progress_json, "progress", "json")]
    for file, schema, kind in files:
        try:
            data = store.read_yaml(file) if kind == "yaml" else store.read_json(file)
            errors = schemas.validate_state(schema, data) if data is not None else ["文件缺失；请用相应工具创建。"]
            loaded[schema] = data
        except (ValueError, TypeError, OSError) as exc:
            loaded[schema], errors = None, [str(exc)]
        except Exception as exc:
            # YAML parser errors are not consistently subclasses of ValueError.
            loaded[schema], errors = None, [str(exc)]
        if errors:
            invalid.append({"file": paths.posix(file), "errors": errors})
    meta = loaded["course"] if isinstance(loaded["course"], dict) else {}
    materials = []
    for material in meta.get("materials", []):
        summary = {key: material.get(key) for key in ("id", "title", "short", "type")}
        file = selected.index_json(material["id"])
        try:
            index = store.read_json(file)
            errors = schemas.validate_state("index", index) if index is not None else ["索引缺失；请用 source_ingest 导入材料。"]
            summary["page_count"] = index.get("page_count") if isinstance(index, dict) else None
            if isinstance(index, dict):
                for key in ("title", "short"):
                    summary[key] = index.get(key, summary[key])
        except (ValueError, TypeError, OSError) as exc:
            errors, summary["page_count"] = [str(exc)], None
        if errors:
            invalid.append({"file": paths.posix(file), "errors": errors})
        materials.append(summary)
    progress = loaded["progress"] if isinstance(loaded["progress"], dict) else {}
    try:
        units = get_units(selected)
    except Exception:
        units = []  # Invalid state is already described in invalid above.
    from .migrate import needs_tracks_upgrade

    mode = teaching.course_mode(selected.study.root, selected.id)
    result = {"root": paths.posix(selected.study.root),
              "course": {"id": meta.get("id", selected.id), "title": meta.get("title"),
                         "rigor": meta.get("rigor", "undergrad"), "language": meta.get("language", "zh"),
                         "materials": materials},
              "teaching": {"mode": mode["id"], "name": mode["name"], "prompt": mode["prompt"]},
              "math_keys": mathkeys.read(selected),
              "units": units, "bookmark": progress.get("bookmark"), "due": 0, "pending": 0,
              "invalid": invalid, "viewer": None, "kind": selected.kind,
              "others": [{"id": cid, "title": other.meta().get("title", cid),
                          "kind": other.kind, "bookmark": other.progress().get("bookmark")}
                         for cid in selected.study.course_ids() if cid != selected.id
                         for other in [Course(selected.study, cid)]],
              "upgrade_needed": selected.study.layout() == 1 or needs_tracks_upgrade(selected.study)}
    if result["kind"] == "track":
        result.update(track_fields(selected.study, meta))
    if len(units) > 40:
        bookmark_unit = (progress.get("bookmark") or {}).get("unit")
        center = next((i for i, u in enumerate(units) if u["id"] == bookmark_unit), 0)
        begin = max(0, center - 5)
        result.update(units=units[begin:begin + 11], units_total=len(units),
                      unit_counts=dict(Counter(u["state"] for u in units)))
    try:
        from . import srs
    except ImportError:
        pass
    else:
        result["due"] = srs.due_count(selected.study)
    try:
        from . import attempts
    except ImportError:
        pass
    else:
        result["pending"] = attempts.pending_count(selected)
    try:
        from . import viewer_http
        viewer_http.ensure_viewer(selected)
        result["viewer"] = viewer_http.viewer_url(selected)
        if hasattr(viewer_http, "viewer_lan_urls"):
            lan_urls = viewer_http.viewer_lan_urls(selected)
            if lan_urls:
                result["viewer_lan"] = lan_urls
    except Exception as exc:
        result["viewer_error"] = str(exc)
    return result


def outline_get() -> dict:
    """读取当前课程的大纲 YAML 原文和单元数量；没有大纲时返回空文本。"""
    course = context.get_course()
    text = store.read_text(course.outline_yaml, "")
    try:
        data = store.loads_yaml(text) or {}
    except Exception as exc:
        raise ToolError(f"大纲 YAML 无法解析：{exc}；请用 outline_save 修正。") from exc
    return {"yaml": text, "units": len(data.get("units", []))}


def _outline_errors(course: Course, outline: dict) -> list[str]:
    errors = schemas.validate_state("outline", outline)
    if errors:
        return errors
    if outline["course"] != course.id:
        errors.append(f"course 必须为当前课程 {course.id!r}。")
    units = outline["units"]
    ids = [unit["id"] for unit in units]
    if len(ids) != len(set(ids)):
        errors.append("单元 id 重复；每个单元须有唯一 id。")
    existing = set(ids)
    materials = set(course.study.material_ids())
    graph = {}
    sources = [("skipped", source) for source in outline.get("skipped", [])]
    for unit in units:
        graph[unit["id"]] = unit.get("prereqs", [])
        for prereq in unit.get("prereqs", []):
            if prereq not in existing:
                errors.append(f"{unit['id']} 的前置单元 {prereq!r} 不存在。")
        if "pages" in unit:
            sources.append((unit["id"], unit["pages"]))
        sources.extend((unit["id"], source) for source in unit.get("extra_sources", []))
    for owner, source in sources:
        sid = source["sid"]
        if sid not in materials:
            errors.append(f"{owner} 的材料 {sid!r} 未导入学习库；先用 source_ingest 导入。")
            continue
        if "printed" not in source and "pdf" not in source:
            continue
        try:
            labels.resolve_range(course.index(sid), source)
        except (ValueError, ToolError) as exc:
            errors.append(f"{owner}: {exc}；请核对材料页码。")
    # Kahn's algorithm avoids recursion limits for large course plans.
    indegree = {uid: 0 for uid in existing}
    children = {uid: [] for uid in existing}
    for uid, prereqs in graph.items():
        for prereq in set(prereqs):
            if prereq in existing:
                indegree[uid] += 1
                children[prereq].append(uid)
    ready = deque(uid for uid, degree in indegree.items() if degree == 0)
    count = 0
    while ready:
        uid = ready.popleft()
        count += 1
        for child in children[uid]:
            indegree[child] -= 1
            if indegree[child] == 0:
                ready.append(child)
    if count != len(existing):
        errors.append("prereqs 存在循环依赖；请移除循环后重试。")
    return errors


def outline_save(yaml_text: str) -> dict:
    """校验并保存课程大纲；检查唯一 id、无环前置依赖、材料与页码，并初始化新单元进度。"""
    course = context.get_course()
    try:
        outline = store.loads_yaml(yaml_text)
    except Exception as exc:
        return {"ok": False, "errors": [f"YAML 解析失败：{exc}"], "units": 0}
    errors = _outline_errors(course, outline)
    if errors:
        return {"ok": False, "errors": errors, "units": 0}
    with store.file_lock(course.outline_yaml), store.file_lock(course.progress_json):
        progress = course.progress()
        states = progress.setdefault("units", {})
        new_ids = {u["id"] for u in outline["units"]}
        for uid in list(states):
            data = states[uid]
            if uid not in new_ids and data["state"] in {"locked", "ready"} and not data.get("started") and not data.get("done"):
                del states[uid]
        satisfied = _satisfied(outline["units"], states)
        for unit in outline["units"]:
            entry = states.setdefault(unit["id"], {"state": "locked"})
            if entry["state"] in {"locked", "ready"}:
                entry["state"] = "ready" if all(p in satisfied for p in unit.get("prereqs", [])) else "locked"
        errors = schemas.validate_state("progress", progress)
        if errors:
            return {"ok": False, "errors": errors, "units": 0}
        store.write_yaml(course.outline_yaml, outline)
        store.write_json(course.progress_json, progress)
    result = {"ok": True, "errors": [], "units": len(outline["units"])}
    return notes.refresh_pages(result, course.study, (course.id,))


def update_progress(course: Course, unit: str, *, state: str | None = None,
                    bookmark: dict | None = None) -> dict:
    """Update one unit and unlock dependents; caller may provide bookmark fields."""
    find_unit(course, unit)
    if state is not None and state not in {"locked", "ready", "active", "done"}:
        raise ToolError("state 须为 locked、ready、active 或 done；请核对后重试 progress_update。")
    with store.file_lock(course.progress_json):
        progress = course.progress()
        states = progress.setdefault("units", {})
        data = states.setdefault(unit, {"state": "ready"})
        at = paths.now_iso()
        if state:
            data["state"] = state
            if state == "active":
                data.setdefault("started", at)
            elif state == "done":
                data["done"] = at
        if course.lesson_md(unit).is_file():
            data["lesson"] = f"lessons/{unit}.md"
        if bookmark is not None or state == "active":
            previous = progress.get("bookmark") or {}
            current = dict(previous) if previous.get("unit") == unit else {}
            current.update(bookmark or {})
            current.update(unit=unit, at=at)
            progress["bookmark"] = current
        unlocked = []
        units = (course.outline() or {}).get("units", [])
        satisfied = _satisfied(units, states)
        for candidate in units:
            entry = states.setdefault(candidate["id"], {"state": "locked"})
            if entry.get("state") == "locked" and all(p in satisfied for p in candidate.get("prereqs", [])):
                entry["state"] = "ready"
                unlocked.append(candidate["id"])
        errors = schemas.validate_state("progress", progress)
        if errors:
            raise ToolError("进度参数无效，未写入；请修正后重试：" + "; ".join(errors))
        store.write_json(course.progress_json, progress)
    return {"bookmark": progress.get("bookmark"), "unit": {"id": unit, **data}, "unlocked": unlocked}


def progress_update(unit: str, state: str | None = None, anchor: str | None = None,
                    step: str | None = None, note: str | None = None) -> dict:
    """更新单元状态和书签；anchor 是标题原文，step 是教学阶段；done 自动解锁满足前置条件的单元。"""
    bookmark = {key: value for key, value in {"anchor": anchor, "step": step, "note": note}.items()
                if value is not None}
    course = context.get_course()
    result = update_progress(course, unit, state=state, bookmark=bookmark if bookmark else None)
    return notes.refresh_pages(result, course.study, (course.id,))


def register(mcp: MCPServer) -> None:
    for tool in (vault_init, course_create, course_open, course_get, course_list, outline_get, outline_save, progress_update):
        mcp.tool()(tool)
