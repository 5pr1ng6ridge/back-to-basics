"""Backed-up, repeatable layout-1 to layout-2 vault migration."""

from __future__ import annotations

import shutil
from contextlib import ExitStack
from pathlib import Path

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import context, paths, store
from .course import ensure_explore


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


def upgrade_vault(study) -> dict:
    """Back up machine state, move legacy materials, and retain the old viewer port."""
    if not study.study_dir.is_dir():
        raise ToolError("学习库缺少 .study 目录；请先调用 vault_init。")
    with store.file_lock(study.study_dir / "upgrade"):
        ids = study.course_ids()
        legacy = [(cid, d) for cid in ids
                  for folder in [study.study_dir / cid / "materials"] if folder.is_dir()
                  for d in sorted(folder.iterdir()) if (d / "index.json").is_file()]
        explore = context.Course(study, context.EXPLORE_ID)
        explore_created = not explore.course_yaml.is_file()
        with ExitStack() as locks:
            # Same lock order as ingest (index then course), held until all copies finish.
            lock_paths = {d / "index.json" for _, d in legacy}
            lock_paths.update(study.library_dir / d.name / "index.json" for _, d in legacy)
            for path in sorted(lock_paths):
                locks.enter_context(store.file_lock(path))
            for cid in ids:
                if cid != context.EXPLORE_ID:
                    locks.enter_context(store.file_lock(study.study_dir / cid / "course.yaml"))
            locks.enter_context(store.file_lock(study.vault_yaml))
            locks.enter_context(store.file_lock(study.state_json))
            config = study.vault_config()
            state = store.read_json(study.state_json, {}) or {}
            old_port = (config.get("viewer") or {}).get("port")
            regular = study.course_ids(include_explore=False)
            cid = study.last_id() or (regular[0] if regular else None)
            old_meta = store.read_yaml(study.study_dir / cid / "course.yaml", {}) or {} if cid else {}
            port = old_port or (old_meta.get("viewer") or {}).get("port") or context.default_port(cid or context.EXPLORE_ID)
            needed = bool(legacy) or not old_port or explore_created or not explore.progress_json.is_file() or "active" in state
            result = {"backup": None, "moved": [], "merged": [], "conflicts": [],
                      "port": int(port), "explore_created": explore_created}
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
            ensure_explore(study)
            if "active" in state:
                state.setdefault("last", state["active"])
                del state["active"]
                store.write_json(study.state_json, state)
        # Windows cannot remove a directory containing an open index lock file.
        # Every source is removed only after all its data was copied successfully.
        for source in removals:
            shutil.rmtree(source)
            if not any(source.parent.iterdir()):
                source.parent.rmdir()
        return result


def vault_upgrade() -> dict:
    """备份 .study（排除缓存）并升级共享材料库；冲突保留两份，重复调用已完成的升级不写入。"""
    return upgrade_vault(context.get_study())


def register(mcp: MCPServer) -> None:
    mcp.tool()(vault_upgrade)
