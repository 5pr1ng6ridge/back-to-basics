"""Read-only concept evidence across notes, materials and every course."""

from __future__ import annotations

from datetime import datetime

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import context, paths, store
from .context import Course


def concept_status(concepts: list[str] | None = None, query: str | None = None, limit: int = 50) -> dict:
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
        raise ToolError("limit 须为非负整数；请重新指定查询数量。")
    if concepts is not None and (not isinstance(concepts, list) or any(
            not isinstance(value, str) or not value.strip() for value in concepts)):
        raise ToolError("concepts 须为非空笔记 id 组成的列表。")
    if query is not None and not isinstance(query, str):
        raise ToolError("query 须为笔记 id、标题或别名的子串。")
    study = context.get_study()
    try:
        from . import notes
    except ImportError:
        entries = []
    else:
        entries = list(notes._all_notes(study))
    note_by_id = {}
    for path, fields, _, _ in entries:
        note_id = fields["id"]
        if note_id in note_by_id:
            raise ToolError(f"笔记 id {note_id!r} 重复；请在 Obsidian 修复后重试。")
        note_by_id[note_id] = (path, fields)
    maps = []
    known = set(note_by_id)
    for sid in study.material_ids():
        for section in (store.read_yaml(study.map_yaml(sid), {}) or {}).get("sections", []):
            maps.append((sid, section))
            known.update(section.get("concepts", []))
            known.update(section.get("uses", []))
    units = []
    for cid in study.course_ids():
        course = Course(study, cid)
        outline_units = (course.outline() or {}).get("units", [])
        if not outline_units:
            continue
        try:
            from . import course as courses
        except ImportError:
            states = course.progress().get("units", {})
        else:
            states = {unit["id"]: unit for unit in courses.get_units(course)}
        latest = {}
        for row in store.read_jsonl(course.attempts_jsonl):
            latest[(row["unit"], row["item"])] = row
        for unit in outline_units:
            known.update(unit.get("concepts", []))
            known.update(unit.get("requires_concepts", []))
            units.append((cid, unit, states.get(unit["id"], {}).get("state"),
                          [row for (uid, _), row in latest.items() if uid == unit["id"]]))
    if concepts is not None:
        selected = list(dict.fromkeys(concepts))[:limit]
    elif query is not None:
        needle = query.casefold()
        selected = []
        for note_id, (_, fields) in sorted(note_by_id.items()):
            aliases = fields.get("aliases") or []
            if isinstance(aliases, str):
                aliases = [aliases]
            if any(needle in str(value).casefold() for value in [note_id, fields.get("title", ""), *aliases]):
                selected.append(note_id)
        selected = selected[:limit]
    else:
        selected = sorted(known)[:limit]
    cards = (store.read_json(study.srs_json, {}) or {}).get("cards", {})
    results = []
    for concept in selected:
        note = None
        if concept in note_by_id:
            path, fields = note_by_id[concept]
            note = {key: fields.get(key) for key in (
                "title", "kind", "status", "understanding", "understand", "compute", "prove")}
            note["path"] = paths.posix(path)
        srs = []
        for card, data in sorted(cards.items()):
            if data.get("note") != concept:
                continue
            fsrs = data.get("fsrs") or {}
            srs.append({"card": card, "type": data.get("type"), **{key: fsrs.get(key) for key in (
                "due", "stability", "difficulty", "reps", "lapses", "last_review")}})
        matched_units, attempts = [], []
        for cid, unit, state, rows in units:
            if concept in unit.get("concepts", []):
                matched_units.append({"course": cid, "unit": unit["id"], "title": unit["title"],
                                      "state": state, "mode": unit.get("mode", "learn")})
                attempts.extend(rows)
        materials, used_by = [], []
        for sid, section in maps:
            if concept in section.get("concepts", []):
                materials.append({"sid": sid, "section": section["id"], "title": section["title"],
                                  **{key: section[key] for key in ("printed", "pdf") if key in section},
                                  "kind": section["kind"]})
            if concept in section.get("uses", []):
                used_by.append({"sid": sid, "section": section["id"]})
        times = [row["at"] for row in attempts if row.get("at")]
        evidence = {"attempts": len(attempts), **{verdict: sum(row.get("verdict") == verdict for row in attempts)
                    for verdict in ("correct", "partial", "incorrect", "pending")},
                    "last_at": max(times, key=datetime.fromisoformat) if times else None}
        results.append({"id": concept, "note": note, "srs": srs, "units": matched_units,
                        "materials": materials, "used_by": used_by, "evidence": evidence})
    return {"concepts": results}


def register(mcp: MCPServer) -> None:
    @mcp.tool(name="concept_status")
    def status_tool(concepts: list[str] | None = None, query: str | None = None, limit: int = 50) -> dict:
        """汇总跨课程概念证据，只读；concepts 指定笔记 id，否则 query 按 id/标题/别名子串查找，均省略则列全部，最多 limit 项。缺失值为 null/空列表。"""
        return concept_status(concepts, query, limit)
