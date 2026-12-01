"""Backed-up, repeatable upgrades for vault layout and retired features."""

from __future__ import annotations

import shutil
from contextlib import ExitStack
from datetime import UTC, datetime
from pathlib import Path

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import context, nodes, notes, paths, store
from .context import Course, Study

_QUESTIONS = "questions.jsonl"


def _copy_tree(source: Path, target: Path, *, backup: bool = False) -> None:
    """Copy through atomic store writes; never replace an existing material file."""
    for child in sorted(source.iterdir()):
        if child.name.endswith(".lock") or backup and child.name == "cache" and child.is_dir():
            continue
        if child.is_symlink():
            raise ToolError(f"迁移不跟随符号链接：{paths.posix(child)}；请先把它替换为库内普通文件或目录。")
        destination = target / child.name
        if child.is_dir():
            destination.mkdir(parents=True, exist_ok=True)
            _copy_tree(child, destination, backup=backup)
        elif not destination.exists():
            # store has no binary read helper; copy original bytes unchanged.
            store.atomic_write_bytes(destination, child.read_bytes())


def _digest(study: context.Study, index: dict) -> str | None:
    if index.get("sha256"):
        return index["sha256"]
    source = (study.root / paths.to_native(index.get("pdf", ""))).resolve()
    if source.is_relative_to(study.root) and source.is_file():
        return store.sha256_file(source)
    return None


def _metadata(index: dict, material: dict, sid: str) -> dict:
    result = dict(index)
    result.setdefault("title", material.get("title", sid))
    result.setdefault("short", material.get("short", sid))
    return result


def _backup(study: context.Study) -> Path:
    base = study.root / ".study-backup" / paths.now().strftime("%Y%m%dT%H%M%S%f")
    target = base
    suffix = 0
    while target.exists():
        suffix += 1
        target = base.with_name(f"{base.name}-{suffix}")
    target.mkdir(parents=True)
    _copy_tree(study.study_dir, target, backup=True)
    return target


def needs_tracks_upgrade(study: Study) -> bool:
    return Course(study, context.EXPLORE_ID).is_explore or (study.study_dir / _QUESTIONS).exists()


def _explore_action(explore: Course) -> str | None:
    if not explore.is_explore:
        return None
    if ((explore.outline() or {}).get("units")
            or any(path.is_file() and not path.name.endswith(".lock") for path in explore.lessons_dir.rglob("*"))
            or store.read_text(explore.attempts_jsonl, "").strip()):
        return "converted"
    return "removed"


def _convert_explore(explore: Course) -> None:
    if explore.outline() is None:
        store.write_yaml(explore.outline_yaml, {"v": 1, "course": explore.id, "units": []})
    meta = explore.meta()
    meta.update(kind="track", title="自由探索（旧专题）", goal="旧的自由探索专题", status="active")
    store.write_yaml(explore.course_yaml, meta)


def _migrate_questions(study: Study, file: Path, course_ids: set[str]) -> int:
    count = 0
    for row in store.read_jsonl(file):
        if row.get("status") != "open":
            continue
        origin = None
        if row.get("course") in course_ids:
            origin = {key: row[key] for key in ("course", "unit") if key in row}
        nodes.capture_fragment(study, row["text"], "chat", origin=origin, legacy_question=row["id"])
        count += 1
    store._retry(file.replace, file.with_name("questions.migrated.jsonl"))
    return count


def _last_regular_bookmark(study: Study) -> str | None:
    latest: tuple[datetime, str] | None = None
    for id in study.regular_course_ids():
        bookmark = Course(study, id).progress().get("bookmark") or {}
        try:
            at = datetime.fromisoformat(bookmark.get("at", ""))
        except (TypeError, ValueError):
            continue
        at = at.replace(tzinfo=UTC) if at.tzinfo is None else at.astimezone(UTC)
        if latest is None or at > latest[0]:
            latest = at, id
    return latest[1] if latest else None


def _detach_explore_notes(study: Study) -> list[str]:
    updated = []
    with store.file_lock(study.study_dir / "note-index"):
        for path, fields, _, _ in notes._all_notes(study):
            if context.EXPLORE_ID not in (fields.get("courses") or []):
                continue
            with store.file_lock(path):
                text = store.read_text(path)
                front, _, _ = notes._parse(text)
                courses = front.get("courses")
                if isinstance(courses, list) and context.EXPLORE_ID in courses:
                    front["courses"] = [id for id in courses if id != context.EXPLORE_ID]
                    store.atomic_write_text(path, notes._replace_frontmatter(text, front))
                    notes._CACHE.pop(path, None)
                    updated.append(path.relative_to(study.root).as_posix())
    return updated


def upgrade_vault(study: Study) -> dict:
    """Back up machine state, move legacy materials, and migrate explore and parked questions."""
    if not study.study_dir.is_dir():
        raise ToolError("学习库缺少 .study 目录；请先调用 vault_init。")
    with store.file_lock(study.study_dir / "upgrade"):
        ids = study.course_ids()
        legacy = [(cid, d) for cid in ids
                  for folder in [study.study_dir / cid / "materials"] if folder.is_dir()
                  for d in sorted(folder.iterdir()) if (d / "index.json").is_file()]
        explore = Course(study, context.EXPLORE_ID)
        questions = study.study_dir / _QUESTIONS
        with ExitStack() as locks:
            # Same lock order as ingest (index then course), held until all copies finish.
            lock_paths = {d / "index.json" for _, d in legacy}
            lock_paths.update(study.library_dir / d.name / "index.json" for _, d in legacy)
            for path in sorted(lock_paths):
                locks.enter_context(store.file_lock(path))
            for cid in ids:
                locks.enter_context(store.file_lock(Course(study, cid).course_yaml))
            if explore.is_explore:
                locks.enter_context(store.file_lock(explore.outline_yaml))
                locks.enter_context(store.file_lock(explore.progress_json))
            if questions.exists():
                locks.enter_context(store.file_lock(questions))
            locks.enter_context(store.file_lock(study.vault_yaml))
            locks.enter_context(store.file_lock(study.state_json))
            config = study.vault_config()
            state = store.read_json(study.state_json, {}) or {}
            old_port = (config.get("viewer") or {}).get("port")
            regular = study.regular_course_ids()
            cid = study.last_id() or (regular[0] if regular else None)
            old_meta = store.read_yaml(study.study_dir / cid / "course.yaml", {}) or {} if cid else {}
            port = old_port or (old_meta.get("viewer") or {}).get("port") or context.default_port(cid or context.EXPLORE_ID)
            action = _explore_action(explore)
            needed = bool(legacy) or not old_port or action is not None or questions.exists() or "active" in state
            result = {"backup": None, "moved": [], "merged": [], "conflicts": [], "port": int(port),
                      "explore": action, "fragments_from_questions": 0, "notes_updated": []}
            if not needed:
                return result
            result["backup"] = paths.posix(_backup(study))
            removals = []
            for cid, source in legacy:
                sid = source.name
                target = study.library_dir / sid
                legacy_index = store.read_json(source / "index.json")
                target_index = store.read_json(target / "index.json")
                meta = store.read_yaml(study.study_dir / cid / "course.yaml", {}) or {}
                material = next((m for m in meta.get("materials", []) if m.get("id") == sid), {})
                if target_index is not None:
                    digest = _digest(study, legacy_index)
                    if not digest or digest != _digest(study, target_index):
                        result["conflicts"].append({"sid": sid, "course": cid,
                                                    "legacy": paths.posix(source), "library": paths.posix(target),
                                                    "reason": "同 sid 的 PDF 哈希不同或无法核对；两份材料均已保留。"})
                        continue
                    index = _metadata(target_index, material, sid)
                    index["pages"] = {**legacy_index.get("pages", {}), **target_index.get("pages", {})}
                    category = "merged"
                else:
                    index = _metadata(legacy_index, material, sid)
                    category = "moved"
                _copy_tree(source, target)
                store.write_json(target / "index.json", index)
                if sid not in result[category]:
                    result[category].append(sid)
                removals.append(source)
            if not old_port:
                config.setdefault("viewer", {})["port"] = int(port)
                store.write_yaml(study.vault_yaml, config)
            if action == "converted":
                _convert_explore(explore)
            surviving_ids = set(ids)
            original_state = state.copy()
            if "active" in state:
                state.setdefault("last", state.pop("active"))
            if action == "removed":
                surviving_ids.discard(explore.id)
                result["notes_updated"] = _detach_explore_notes(study)
                if state.get("last") == explore.id:
                    replacement = _last_regular_bookmark(study)
                    if replacement is None:
                        del state["last"]
                    else:
                        state["last"] = replacement
            if questions.exists():
                result["fragments_from_questions"] = _migrate_questions(study, questions, surviving_ids)
            if state != original_state:
                store.write_json(study.state_json, state)
        # Windows cannot remove a directory containing an open index lock file.
        # Every source is removed only after all its data was copied successfully.
        for source in removals:
            shutil.rmtree(source)
            if not any(source.parent.iterdir()):
                source.parent.rmdir()
        if action == "removed":
            shutil.rmtree(explore.dir)
        return result


def vault_upgrade() -> dict:
    """备份 .study，升级共享材料库、旧探索课程和暂存问题；冲突保留两份，已完成的升级可重复调用。"""
    study = context.get_study()
    result = upgrade_vault(study)
    # An upgrade can change the viewer URL in every course map.
    return notes.refresh_pages(result, study, all_courses=result["backup"] is not None)


def register(mcp: MCPServer) -> None:
    mcp.tool()(vault_upgrade)
