"""PDF ingestion, printed-page detection and serialized PDFium rendering."""

from __future__ import annotations

import io
import re
import threading
from collections import defaultdict
from contextlib import closing
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image as PILImage, ImageChops
from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import context, labels, paths, schemas, store
from .context import Course

# PDFium is not thread safe, including text extraction and document destruction.
_PDFIUM_LOCK = threading.RLock()
_RENDER_DEFAULTS = {"long_edge": 1600, "gray": True, "crop": True}
_EDGE_NUMBER = re.compile(r"^([0-9]{1,4})(?=\s|$)|(?<=\s)([0-9]{1,4})$")


def _candidates(page_texts: dict[int, str]) -> dict[int, set[int]]:
    found = {}
    for pdf, text in page_texts.items():
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        numbers = set()
        for line in lines[:2] + lines[-2:]:
            for match in _EDGE_NUMBER.finditer(line):
                n = int(match.group(1) or match.group(2))
                if n > 0:
                    numbers.add(n)
        found[pdf] = numbers
    return found


def _validate_labels(index: dict) -> list[str]:
    errors = schemas.validate_state("index", index)
    if errors:
        return errors
    expected = 1
    seen = set()
    for r in index["labels"]:
        lo, hi = r["pdf"]
        if lo != expected or hi < lo or hi > index["page_count"]:
            errors.append("页码区间须按顺序连续覆盖 1..page_count，且起点不大于终点。")
            return errors
        expected = hi + 1
        for pdf in range(lo, hi + 1):
            printed = labels.pdf_to_printed(index, pdf)
            if printed is not None:
                if printed in seen or labels.printed_to_pdf(index, printed) != pdf:
                    errors.append(f"印刷页 {printed} 重复，不能唯一定位；请调整 ranges。")
                    return errors
                seen.add(printed)
    if expected != index["page_count"] + 1:
        errors.append("页码区间必须覆盖全部 PDF 页；未编号页请用 style=none。")
    return errors


def detect_labels(page_texts: dict[int, str], page_count: int) -> list[dict]:
    """Infer stable arabic offsets from the first/last two nonempty lines.

    Missing or bad headers do not split a run. Unsupported front matter remains
    unnumbered. Repeated printed labels cannot be represented unambiguously by
    labels.printed_to_pdf; later overlapping runs are left unnumbered.
    """
    if page_count < 1:
        raise ValueError("page_count must be positive")
    offsets = defaultdict(list)
    for pdf, numbers in _candidates(page_texts).items():
        if 1 <= pdf <= page_count:
            for number in numbers:
                offsets[pdf - number].append(pdf)
    runs = []
    minimum = 2 if page_count <= 10 else 4
    gap = max(8, min(30, page_count // 10))
    for offset, evidence in offsets.items():
        groups = [[]]
        for pdf in sorted(evidence):
            if groups[-1] and pdf - groups[-1][-1] > gap:
                groups.append([])
            groups[-1].append(pdf)
        for group in groups:
            lo, hi = group[0], group[-1]
            if len(group) >= minimum and len(group) / (hi - lo + 1) >= 0.18:
                runs.append((len(group), lo, hi, offset))
    # The strongest run wins over accidental numbers in body text/TOC.
    selected = []
    for run in sorted(runs, reverse=True):
        _, lo, hi, _ = run
        if not any(lo <= old[2] and hi >= old[1] for old in selected):
            selected.append(run)
    selected.sort(key=lambda r: r[1])
    ranges = []
    for i, (_, lo, hi, offset) in enumerate(selected):
        previous_end = selected[i - 1][2] + 1 if i else 1
        start_pdf = max(previous_end, offset + 1)
        start_pdf = min(lo, start_pdf)
        end_pdf = page_count
        if i + 1 < len(selected):
            nxt = selected[i + 1]
            end_pdf = max(hi + 1, min(nxt[1], nxt[3] + 1)) - 1
        if ranges and start_pdf <= ranges[-1]["pdf"][1]:
            start_pdf = ranges[-1]["pdf"][1] + 1
        cursor = ranges[-1]["pdf"][1] + 1 if ranges else 1
        if start_pdf > cursor:
            ranges.append({"pdf": [cursor, start_pdf - 1], "style": "none"})
        ranges.append({"pdf": [start_pdf, end_pdf], "style": "arabic", "start": start_pdf - offset})
    if not ranges:
        return [{"pdf": [1, page_count], "style": "none"}]
    # Ambiguous appendix restarts: preserve the uniquely resolvable earlier run.
    used = set()
    for r in ranges:
        if r["style"] != "arabic":
            continue
        printed = set(range(r["start"], r["start"] + r["pdf"][1] - r["pdf"][0] + 1))
        if printed & used:
            r.pop("start")
            r["style"] = "none"
        else:
            used.update(printed)
    probe = {"v": 1, "id": "probe", "pdf": "probe.pdf", "page_count": page_count,
             "labels": ranges, "toc": [], "render": _RENDER_DEFAULTS, "pages": {}}
    errors = _validate_labels(probe)
    if errors:
        raise ValueError("; ".join(errors))
    return ranges


def _samples(index: dict) -> list[dict]:
    out = []
    for r in index["labels"]:
        for pdf in dict.fromkeys([r["pdf"][0], (sum(r["pdf"]) // 2), r["pdf"][1]]):
            out.append({"pdf": pdf, "printed": labels.pdf_to_printed(index, pdf)})
    return out[:12]


def _attached_meta(course: Course, sid: str, index: dict) -> dict:
    meta = course.meta()
    material = {"id": sid, "type": "pdf", "title": index["title"],
                "short": index["short"], "pdf": index["pdf"]}
    old = any(m["id"] == sid for m in meta["materials"])
    meta["materials"] = [material if m["id"] == sid else m for m in meta["materials"]]
    if not old:
        meta["materials"].append(material)
    errors = schemas.validate_state("course", meta)
    if errors:
        raise ToolError("材料信息无效；请修正后重试：" + "; ".join(errors))
    return meta


def source_attach(sid: str) -> dict:
    """把共享材料库中已有材料附加到当前课程，不复制或重新提取 PDF。"""
    course = context.get_course()
    with store.file_lock(course.index_json(sid)), store.file_lock(course.course_yaml):
        material = course.material(sid)
        index = course.index(sid)
        store.write_yaml(course.course_yaml, _attached_meta(course, sid, {**index, **material}))
    return {"course": course.id, "material": material}


def source_list() -> dict:
    """列出共享材料库的页数、已转录页数、关联课程及知识地图状态。"""
    study = context.get_study()
    materials = []
    for sid in study.material_ids():
        index, material = study.index(sid), study.material(sid)
        transcribed = sum((study.text_dir(sid) / f"p{pdf:04d}.md").is_file()
                          for pdf in range(1, index["page_count"] + 1))
        materials.append({"id": sid, "title": material["title"], "short": material["short"],
                          "page_count": index["page_count"], "transcribed": transcribed,
                          "courses": study.material_courses(sid), "has_map": study.map_yaml(sid).is_file()})
    return {"materials": materials}


def ingest(course: Course, sid: str, pdf_path: Path, *, title: str | None = None,
           short: str | None = None) -> dict:
    """Copy a PDF, extract its text layer and outline, and initialize its index."""
    source = paths.to_native(pdf_path).resolve()
    if not source.is_file():
        raise ToolError(f"PDF 文件不存在：{paths.posix(source)}；请检查 pdf_path 后重试 source_ingest。")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", sid):
        raise ToolError("材料 sid 只能包含小写字母、数字和连字符，且须以字母或数字开头。")
    folder = course.study.vault_config().get("folders", {}).get("sources", "来源")
    destination = (course.study.root / folder / f"{sid}.pdf").resolve()
    if not destination.is_relative_to(course.study.root.resolve()):
        raise ToolError("sources 目录必须在学习库内；请修正 vault.yaml 的 folders.sources。")
    relative_pdf = destination.relative_to(course.study.root).as_posix()
    digest = store.sha256_file(source)
    with store.file_lock(course.index_json(sid)), store.file_lock(course.course_yaml):
        previous = store.read_json(course.index_json(sid))
        if previous is not None:
            previous_digest = previous.get("sha256")
            if not previous_digest:
                old_pdf = (course.study.root / paths.to_native(previous["pdf"])).resolve()
                if old_pdf.is_relative_to(course.study.root) and old_pdf.is_file():
                    previous_digest = store.sha256_file(old_pdf)
            if previous_digest != digest:
                raise ToolError("该 sid 已对应另一份 PDF（或无法核对原文件）；请使用不同 sid，避免覆盖共享材料。")
            material = course.material(sid)
            index = {**previous, "sha256": digest,
                     "title": title if title is not None else material["title"],
                     "short": short if short is not None else material["short"]}
            errors = _validate_labels(index)
            if errors:
                raise ToolError("PDF 索引无效；请检查材料索引：" + "; ".join(errors))
            meta = _attached_meta(course, sid, index)
            if index != previous:
                store.write_json(course.index_json(sid), index)
            store.write_yaml(course.course_yaml, meta)
            return _ingest_result(index, {})
        index = {"title": title if title is not None else source.stem,
                 "short": short if short is not None else sid, "pdf": relative_pdf}
        meta = _attached_meta(course, sid, index)
        page_texts = {}
        toc = []
        try:
            with _PDFIUM_LOCK, pdfium.PdfDocument(source) as document:
                page_count = len(document)
                for item in document.get_toc():
                    dest = item.get_dest()
                    page_index = dest.get_index() if dest else None
                    if page_index is None or not 0 <= page_index < page_count:
                        continue
                    entry = {"title": item.get_title(), "level": item.level + 1, "pdf": page_index + 1}
                    section = labels.parse_section(entry["title"])
                    if section:
                        entry["section"] = section
                    toc.append(entry)
                for i in range(page_count):
                    with closing(document[i]) as page, closing(page.get_textpage()) as textpage:
                        page_texts[i + 1] = textpage.get_text_range()
        except (pdfium.PdfiumError, OSError, ValueError) as exc:
            raise ToolError(f"无法读取 PDF：{exc}；请确认文件完整且未加密，再重试 source_ingest。") from exc
        if page_count < 1:
            raise ToolError("PDF 没有页面；请提供含页面的 PDF。")
        index = {"v": 1, "id": sid, "pdf": relative_pdf, "sha256": digest,
                 "title": index["title"], "short": index["short"],
                 "page_count": page_count, "labels": detect_labels(page_texts, page_count),
                 "toc": toc, "render": dict(_RENDER_DEFAULTS), "pages": {}}
        errors = _validate_labels(index)
        if errors:
            raise ToolError("PDF 索引无效；请检查 PDF 或设置页码区间：" + "; ".join(errors))
        if destination != source and (not destination.is_file() or store.sha256_file(destination) != digest):
            # store has no binary read helper; original bytes are copied untouched.
            store.atomic_write_bytes(destination, source.read_bytes())
        for pdf, text in page_texts.items():
            store.atomic_write_text(course.ocr_dir(sid) / f"p{pdf:04d}.txt", text)
        store.write_json(course.index_json(sid), index)
        store.write_yaml(course.course_yaml, meta)
    return _ingest_result(index, page_texts)


def _ingest_result(index: dict, page_texts: dict[int, str]) -> dict:
    preview = [{**entry, "printed": labels.pdf_to_printed(index, entry["pdf"])}
               for entry in index.get("toc", []) if entry["level"] <= 2][:60]
    evidence = [{"pdf": pdf, "detected": int(printed)}
                for pdf, numbers in _candidates(page_texts).items()
                if (printed := labels.pdf_to_printed(index, pdf)) is not None
                and printed.isdigit() and int(printed) in numbers]
    if len(evidence) > 6:
        evidence = [evidence[i * (len(evidence) - 1) // 5] for i in range(6)]
    warnings = []
    if any(r["style"] == "none" for r in index["labels"][1:]):
        warnings.append("后部存在未编号区间，可能是附录重新编号与正文页码重复；请用 pdf= 定位这些页。")
    if all(r["style"] == "none" for r in index["labels"]):
        warnings.append("文本层未提供可靠的印刷页码（扫描 PDF 可能没有文本层）；请用 page_image 阅读页码与目录，"
                        "再用 source_set_labels 设置区间；多卷重置页码可设置 prefix。")
    return {"page_count": index["page_count"], "toc_count": len(index.get("toc", [])), "toc": preview,
            "labels": index["labels"], "evidence": evidence, "warnings": warnings}


def render_page(course: Course, sid: str, pdf: int) -> Path:
    """Render an uncached PDF page to an optimized, optionally cropped PNG."""
    course.material(sid)
    index = course.index(sid)
    if type(pdf) is not int or not 1 <= pdf <= index["page_count"]:
        raise ToolError(f"PDF 页码须在 1..{index['page_count']} 内；请先用 page_resolve 核对页码。")
    cached = course.cache_dir(sid) / f"p{pdf:04d}.png"
    with _PDFIUM_LOCK:
        if cached.is_file() and cached.stat().st_size:
            return cached.resolve()
        source = (course.study.root / paths.to_native(index["pdf"])).resolve()
        if not source.is_relative_to(course.study.root.resolve()) or not source.is_file():
            raise ToolError("来源 PDF 不存在或不在学习库内；请重新调用 source_ingest。")
        render = {**_RENDER_DEFAULTS, **index.get("render", {})}
        try:
            with pdfium.PdfDocument(source) as document, closing(document[pdf - 1]) as page:
                scale = render["long_edge"] / max(page.get_size())
                with closing(page.render(scale=scale, grayscale=render["gray"])) as bitmap:
                    image = bitmap.to_pil().copy()
            image = image.convert("L" if render["gray"] else "RGB")
            if render["crop"]:
                white = PILImage.new("L", image.size, 255)
                difference = ImageChops.difference(image.convert("L"), white)
                box = difference.point(lambda p: 255 if p > 20 else 0).getbbox()
                if box:
                    x0, y0, x1, y1 = box
                    image = image.crop((max(0, x0 - 12), max(0, y0 - 12),
                                        min(image.width, x1 + 12), min(image.height, y1 + 12)))
            buffer = io.BytesIO()
            image.save(buffer, format="PNG", optimize=True)
            store.atomic_write_bytes(cached, buffer.getvalue())
        except (pdfium.PdfiumError, OSError, ValueError) as exc:
            raise ToolError(f"页面渲染失败：{exc}；请核对来源 PDF 后重试 page_image。") from exc
    return cached.resolve()


def _resolve(course: Course, sid: str, printed: int | str | None, pdf: int | None) -> tuple[dict, int]:
    course.material(sid)
    index = course.index(sid)
    if (printed is None) == (pdf is None):
        raise ToolError("请只提供 printed（印刷页）或 pdf（从 1 起的 PDF 页）其中一个。")
    if printed is not None:
        try:
            pdf = labels.printed_to_pdf(index, printed)
        except ValueError as exc:
            raise ToolError(f"{exc}；请用 source_set_labels 核对页码区间。") from exc
    if type(pdf) is not int or not 1 <= pdf <= index["page_count"]:
        raise ToolError(f"PDF 页码须在 1..{index['page_count']} 内；请核对后重试。")
    return index, pdf


def source_ingest(sid: str, pdf_path: str, title: str | None = None, short: str | None = None) -> dict:
    """导入共享材料库并附加到当前课程；同 sid 同 PDF 直接复用，不同 PDF 须换 sid。"""
    return ingest(context.get_course(), sid, paths.to_native(pdf_path), title=title, short=short)


def source_set_labels(sid: str, ranges: list[dict]) -> dict:
    """校正材料页码：ranges 须连续覆盖全部 PDF 页，style 为 none/arabic/roman，编号段带 start。"""
    course = context.get_course()
    course.material(sid)
    with store.file_lock(course.index_json(sid)):
        index = course.index(sid)
        index["labels"] = ranges
        errors = _validate_labels(index)
        if errors:
            raise ToolError("页码区间无效；请修改 ranges 后重试：" + "; ".join(errors))
        store.write_json(course.index_json(sid), index)
    return {"labels": ranges, "samples": _samples(index)}


def source_toc(sid: str, max_level: int | None = None) -> dict:
    """读取教材完整目录及印刷页码；max_level 可限制目录深度（1 为章），供课程大纲规划使用。"""
    course = context.get_course()
    course.material(sid)
    index = course.index(sid)
    if max_level is not None and (type(max_level) is not int or max_level < 1):
        raise ToolError("max_level 须为正整数或省略；1 表示只看章级目录。")
    return {"page_count": index["page_count"],
            "toc": [{"title": e["title"], "level": e["level"],
                     "section": e.get("section") or labels.parse_section(e["title"]),
                     "pdf": e["pdf"], "printed": labels.pdf_to_printed(index, e["pdf"])}
                    for e in index.get("toc", []) if max_level is None or e["level"] <= max_level]}


def page_resolve(sid: str, printed: int | str | None = None, pdf: int | None = None) -> dict:
    """按印刷页 printed 或从 1 起的 PDF 页 pdf 定位，返回引用标签、章节和转录状态。"""
    course = context.get_course()
    index, pdf = _resolve(course, sid, printed, pdf)
    printed = labels.pdf_to_printed(index, pdf)
    return {"pdf": pdf, "printed": printed, "section": labels.section_for_pdf(index, pdf),
            "label": labels.cite_label(course.material(sid), index, printed) if printed else None,
            "transcribed": (course.text_dir(sid) / f"p{pdf:04d}.md").is_file()}


def page_image(sid: str, printed: int | str | None = None, pdf: int | None = None,
               count: int = 1, inline: bool = False) -> list:
    """读取连续 1..8 页图像。始终返回列表：首项为含绝对路径的 JSON；inline=True 时追加 Image 图像。"""
    course = context.get_course()
    index, first = _resolve(course, sid, printed, pdf)
    if type(count) is not int or not 1 <= count <= 8:
        raise ToolError("count 须为 1..8；需要更多页面请分批调用 page_image。")
    if first + count - 1 > index["page_count"]:
        raise ToolError("请求超出 PDF 末页；请减少 count。")
    pages = [{"pdf": n, "printed": labels.pdf_to_printed(index, n),
              "path": paths.posix(render_page(course, sid, n))} for n in range(first, first + count)]
    return [store.dumps_json({"pages": pages}), *([Image(path=p["path"]) for p in pages] if inline else [])]


def register(mcp: MCPServer) -> None:
    for tool in (source_ingest, source_attach, source_list, source_set_labels, source_toc, page_resolve):
        mcp.tool()(tool)
    mcp.tool(structured_output=False)(page_image)
