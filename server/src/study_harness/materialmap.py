"""Material section maps and deterministic outline coverage."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import context, labels, schemas, store


def _pdf_range(index: dict, source: dict) -> tuple[int, int]:
    """Resolve an inclusive range, rejecting reversed, missing or out-of-book pages."""
    return labels.resolve_range(index, source)


def _overlaps(first: tuple[int, int], second: tuple[int, int]) -> bool:
    return first[0] <= second[1] and second[0] <= first[1]


def _range_fields(section: dict) -> dict:
    return {key: section[key] for key in ("printed", "pdf") if key in section}


def material_map_get(sid: str) -> dict:
    study = context.get_study()
    study.index(sid)
    text = store.read_text(study.map_yaml(sid), "")
    try:
        data = store.loads_yaml(text)
    except Exception as exc:
        raise ToolError(f"材料地图 YAML 无法解析；请用 material_map_save 修正：{exc}") from exc
    return {"sid": sid, "map": data, "yaml": text,
            "sections": len(data.get("sections", [])) if isinstance(data, dict) else 0}


def material_map_save(sid: str, yaml_text: str) -> dict:
    study = context.get_study()
    index = study.index(sid)
    result = {"ok": False, "errors": [], "warnings": [], "sections": 0}
    try:
        data = store.loads_yaml(yaml_text)
    except Exception as exc:
        result["errors"].append(f"YAML 解析失败：{exc}")
        return result
    errors = result["errors"] = schemas.validate_state("map", data)
    if errors:
        return result
    if data["sid"] != sid:
        errors.append(f"地图 sid 必须为参数 {sid!r}。")
    ids = set()
    ranges = []
    for section in data["sections"]:
        section_id = section["id"]
        if section_id in ids:
            errors.append(f"章节 id {section_id!r} 重复；请为每节使用唯一 id。")
        ids.add(section_id)
        try:
            interval = _pdf_range(index, section)
        except ValueError as exc:
            errors.append(f"章节 {section_id}：{exc}；请核对页码。")
            continue
        for previous_id, previous_range in ranges:
            if _overlaps(interval, previous_range):
                result["warnings"].append(f"章节 {previous_id} 与 {section_id} 的页码范围重叠。")
        ranges.append((section_id, interval))
    if errors:
        return result
    with store.file_lock(study.map_yaml(sid)):
        store.write_yaml(study.map_yaml(sid), data)
    result.update(ok=True, sections=len(data["sections"]))
    return result


def outline_coverage(sid: str | None = None) -> dict:
    course = context.get_course()
    study = course.study
    outline = course.outline() or {}
    sources = []
    for unit in outline.get("units", []):
        for source in ([unit["pages"]] if "pages" in unit else []) + unit.get("extra_sources", []):
            sources.append((unit, source))
    skipped = outline.get("skipped", [])
    sids = [sid] if sid is not None else sorted({source["sid"] for _, source in sources}
                                             | {source["sid"] for source in skipped})
    result = {"materials": [], "summary": {"covered": 0, "skipped": 0, "unassigned": 0}, "no_map": []}
    for material_id in sids:
        index = study.index(material_id)
        data = store.read_yaml(study.map_yaml(material_id))
        if data is None:
            result["no_map"].append(material_id)
            continue
        try:
            unit_ranges = [(unit, _pdf_range(index, source)) for unit, source in sources
                           if source["sid"] == material_id and ("printed" in source or "pdf" in source)]
            skip_ranges = [_pdf_range(index, source) for source in skipped
                           if source["sid"] == material_id and ("printed" in source or "pdf" in source)]
            skip_ids = {source["section"] for source in skipped
                        if source["sid"] == material_id and "section" in source}
            sections = []
            for section in data["sections"]:
                interval = _pdf_range(index, section)
                units = {unit["id"]: {"unit": unit["id"], "mode": unit.get("mode", "learn")}
                         for unit, span in unit_ranges if _overlaps(interval, span)}
                status = "covered" if units else "skipped" if section["id"] in skip_ids or any(
                    _overlaps(interval, span) for span in skip_ranges) else "unassigned"
                sections.append({"id": section["id"], "title": section["title"], **_range_fields(section),
                                 "kind": section["kind"], "status": status, "units": list(units.values())})
                result["summary"][status] += 1
        except (ValueError, KeyError, TypeError) as exc:
            raise ToolError(f"材料 {material_id} 的地图或大纲页码无效；请修正后重试：{exc}") from exc
        result["materials"].append({"sid": material_id, "sections": sections})
    return result


def register(mcp: MCPServer) -> None:
    @mcp.tool(name="material_map_get")
    def get_tool(sid: str) -> dict:
        """读取库内材料 sid 的章节概念地图和 YAML；尚未建图时 map 为 null。"""
        return material_map_get(sid)

    @mcp.tool(name="material_map_save")
    def save_tool(sid: str, yaml_text: str) -> dict:
        """校验并保存材料 sid 的地图 YAML；printed/pdf 为闭区间，重叠只警告，错误时不写入。"""
        return material_map_save(sid, yaml_text)

    @mcp.tool(name="outline_coverage")
    def coverage_tool(sid: str | None = None) -> dict:
        """核对当前课程的地图章节覆盖：已覆盖、主动跳过、未分配；sid 可限定任意库内材料。"""
        return outline_coverage(sid)
