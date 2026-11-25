"""Vision transcripts, original PDF text and course-wide text search."""

from __future__ import annotations

import re

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import context, labels, paths, schemas, store
from .context import Course

_OCR_NOTE = "OCR 文本层中的公式不可靠；请用 page_image 核对公式并保存视觉转录。"


def get_transcript(course: Course, sid: str, pdf: int) -> str | None:
    """Return the stored Markdown (including provenance frontmatter), if present."""
    path = course.text_dir(sid) / f"p{pdf:04d}.md"
    try:
        return store.read_text(path)
    except FileNotFoundError:
        return None


def ocr_text(course: Course, sid: str, pdf: int) -> str | None:
    """Return the original PDF text layer, or None when not extracted."""
    try:
        return store.read_text(course.ocr_dir(sid) / f"p{pdf:04d}.txt")
    except FileNotFoundError:
        return None


def page_text(sid: str, printed: int | str | None = None, pdf: int | None = None,
              count: int = 1, layer: str = "best") -> dict:
    """读取连续 1..10 页文本；best 优先视觉转录，否则 OCR；layer 可为 best/transcript/ocr。"""
    from .pages import _resolve

    course = context.get_course()
    index, first = _resolve(course, sid, printed, pdf)
    if type(count) is not int or not 1 <= count <= 10:
        raise ToolError("count 须为 1..10；更多页面请分批调用 page_text。")
    if layer not in {"best", "transcript", "ocr"}:
        raise ToolError("layer 请选择 best、transcript 或 ocr。")
    if first + count - 1 > index["page_count"]:
        raise ToolError("请求超出 PDF 末页；请减少 count。")
    pages = []
    for n in range(first, first + count):
        text = get_transcript(course, sid, n) if layer != "ocr" else None
        chosen = "transcript"
        if text is None and layer != "transcript":
            text, chosen = ocr_text(course, sid, n), "ocr"
        entry = {"pdf": n, "printed": labels.pdf_to_printed(index, n), "layer": chosen, "text": text}
        if chosen == "ocr":
            entry["note"] = _OCR_NOTE
        pages.append(entry)
    return {"pages": pages}


def transcript_save(sid: str, pdf: int, markdown: str, model: str) -> dict:
    """保存视觉转录草稿及模型来源；pdf 从 1 起，Markdown 须使用 $/$$ 公式；lint 错误时不写入。"""
    from .pages import _resolve

    course = context.get_course()
    _resolve(course, sid, None, pdf)
    warnings = []
    try:
        from . import lint
    except ImportError:
        warnings.append("lint 模块尚不可用，已跳过转录检查；请在模块可用后重新保存校验。")
        errors = []
    else:
        result = lint.lint_markdown(course, markdown, kind="transcript")
        errors = result.get("errors", [])
        warnings.extend(result.get("warnings", []))
    target = course.text_dir(sid) / f"p{pdf:04d}.md"
    if errors:
        return {"ok": False, "path": None, "errors": errors, "warnings": warnings}
    at = paths.now_iso()
    with store.file_lock(course.index_json(sid)):
        index = course.index(sid)
        frontmatter = {"pdf": pdf, "printed": labels.pdf_to_printed(index, pdf),
                       "section": labels.section_for_pdf(index, pdf), "model": model,
                       "at": at, "status": "draft"}
        index.setdefault("pages", {})[str(pdf)] = {"t": "draft", "model": model, "at": at}
        errors = schemas.validate_state("index", index)
        if errors:
            return {"ok": False, "path": None, "errors": errors, "warnings": warnings}
        store.atomic_write_text(target, "---\n" + store.dumps_yaml(frontmatter) + "---\n\n" + markdown)
        store.write_json(course.index_json(sid), index)
    return {"ok": True, "path": paths.posix(target), "errors": [], "warnings": warnings}


def transcript_status(sid: str, printed_from: int | str, printed_to: int | str) -> dict:
    """查看含首尾印刷页范围的转录情况；支持多卷前缀页码；done/missing 返回印刷页码。"""
    course = context.get_course()
    course.material(sid)
    index = course.index(sid)
    done, missing = [], []
    try:
        lo, hi = labels.resolve_range(index, {"printed": [printed_from, printed_to]})
        for pdf in range(lo, hi + 1):
            printed = labels.pdf_to_printed(index, pdf)
            if printed is None:
                continue
            if type(printed_from) is int and type(printed_to) is int and printed.isdigit():
                printed = int(printed)
            (done if (course.text_dir(sid) / f"p{pdf:04d}.md").is_file() else missing).append(printed)
    except ValueError as exc:
        raise ToolError(f"{exc}；请核对 source_set_labels 或缩小印刷页范围。") from exc
    return {"total": len(done) + len(missing), "done": done, "missing": missing}


def _body(text: str) -> str:
    if text.startswith("---\n"):
        parts = text.split("\n---", 1)
        if len(parts) == 2:
            return parts[1].lstrip("\r\n")
    return text


def text_search(query: str, sid: str | None = None, regex: bool = False, limit: int = 20,
                scope: str = "course") -> dict:
    """先转录后 OCR 搜索；scope=course 搜索当前课程材料，all 搜索共享库；sid 可指定库中任意材料。"""
    course = context.get_course()
    if scope not in {"course", "all"}:
        raise ToolError("scope 须为 course（当前课程）或 all（整个材料库）。")
    if not query or (not regex and not re.sub(r"\s", "", query)):
        raise ToolError("query 不能为空；请输入要查找的文字或正则表达式。")
    if type(limit) is not int or limit < 1:
        raise ToolError("limit 须为正整数；请设置需要的最大结果数。")
    try:
        pattern = re.compile(query) if regex else None
    except re.error as exc:
        raise ToolError(f"正则表达式无效：{exc}；请修正 query 或使用 regex=False。") from exc
    if sid is not None:
        materials = [course.material(sid)]
    elif scope == "all":
        materials = [course.study.material(sid) for sid in course.study.material_ids()]
    else:
        materials = course.meta().get("materials", [])
    results = []
    seen = set()
    needle = re.sub(r"\s", "", query)
    for layer in ("transcript", "ocr"):
        for material in materials:
            material_id = material["id"]
            if material.get("type") != "pdf":
                continue
            index = course.index(material_id)
            directory = course.text_dir(material_id) if layer == "transcript" else course.ocr_dir(material_id)
            extension = "md" if layer == "transcript" else "txt"
            for path in sorted(directory.glob(f"p*.{extension}")):
                match = re.fullmatch(r"p(\d+)\.(?:md|txt)", path.name)
                if not match:
                    continue
                pdf = int(match.group(1))
                if not 1 <= pdf <= index["page_count"] or (material_id, pdf) in seen:
                    continue
                text = _body(store.read_text(path)) if layer == "transcript" else store.read_text(path)
                if pattern:
                    match = pattern.search(text)
                    if not match:
                        continue
                    position = match.start()
                else:
                    positions = [i for i, char in enumerate(text) if not char.isspace()]
                    compact = "".join(text[i] for i in positions)
                    found = compact.find(needle)
                    if found < 0:
                        continue
                    position = positions[found]
                lo = max(0, position - 30)
                snippet = text[lo:lo + 80].replace("\n", " ").replace("\r", " ")
                results.append({"sid": material_id, "pdf": pdf,
                                "printed": labels.pdf_to_printed(index, pdf), "layer": layer,
                                "snippet": snippet})
                seen.add((material_id, pdf))
                if len(results) >= limit:
                    return {"results": results}
    return {"results": results}


def register(mcp: MCPServer) -> None:
    for tool in (page_text, transcript_save, transcript_status, text_search):
        mcp.tool()(tool)
