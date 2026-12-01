"""课程 Markdown 校验；保留源码行号，代码块和行内代码不参与正文检查。"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from typing import Any
from urllib.parse import unquote

from markdown_it import MarkdownIt
from markdown_it.common.utils import unescapeAll

from . import figure, labels, paths, schemas


@dataclass
class _Fence:
    start: int
    end: int
    line: int
    info: str
    body: str
    closed: bool


def _fences(md: str) -> list[_Fence]:
    # CommonMark handles container indentation and ignores fence examples inside code.
    offsets = [0, *(match.end() for match in re.finditer(r"\r\n?|\n", md)), len(md)]
    # The parser's default 20-level limit must not hide widgets rendered by the viewer.
    parser = MarkdownIt("commonmark", {"maxNesting": len(md) + 1})
    result = []
    for token in parser.parse(md):
        if token.type != "fence":
            continue
        start, end = token.map
        body_lines = token.content.count("\n") + int(bool(token.content) and not token.content.endswith("\n"))
        # An implicit EOF/container close has no extra source line after the body.
        closed = end - start == body_lines + 2
        info = unescapeAll(token.info).strip().split()
        result.append(_Fence(offsets[start], offsets[end], start + 1,
                             info[0] if info else "", token.content, closed))
    return result


def _blank(text: str) -> str:
    return re.sub(r"[^\r\n]", " ", text)


def _escaped(text: str, i: int) -> bool:
    n = 0
    while i > 0 and text[i - 1] == "\\":
        n += 1
        i -= 1
    return n % 2 == 1


def _prose(md: str) -> str:
    chars = list(md)
    for fence in _fences(md):
        chars[fence.start:fence.end] = _blank(md[fence.start:fence.end])
    text = "".join(chars)
    i = 0
    while i < len(text):
        if text[i] != "`" or _escaped(text, i):
            i += 1
            continue
        end = i + 1
        while end < len(text) and text[end] == "`":
            end += 1
        run = end - i
        close = re.search(r"(?<!`)`{" + str(run) + r"}(?!`)", text[end:])
        if close:
            stop = end + close.end()
            chars[i:stop] = _blank(text[i:stop])
            i = stop
        else:
            i = end
    return "".join(chars)


def extract_widgets(md: str) -> list[tuple[str, dict | None, str | None, int]]:
    """提取 widget 围栏，返回类型、JSON 对象、解析错误和围栏起始行号。"""
    result = []
    for fence in _fences(md):
        if not fence.info.startswith("widget:"):
            continue
        widget_type = fence.info[len("widget:"):].strip()
        obj, error = None, None
        if not fence.closed:
            error = "组件代码围栏未闭合"
        else:
            try:
                value = json.loads(fence.body)
                if not isinstance(value, dict):
                    error = "组件 JSON 必须是一个对象"
                else:
                    obj = value
            except json.JSONDecodeError as exc:
                hint = ""
                if re.search(r",\s*[}\]]", fence.body):
                    hint += "；JSON 不允许尾逗号（trailing comma）"
                if re.search(r"(?:^|[{,\s])'[^']*'\s*:", fence.body):
                    hint += "；JSON 属性名必须用双引号，不能用单引号"
                error = f"JSON 解析失败（第 {fence.line + exc.lineno} 行，第 {exc.colno} 列）：{exc.msg}{hint}"
        result.append((widget_type, obj, error, fence.line))
    return result


def _unit(course, unit: str) -> dict:
    try:
        from . import course as course_module
    except ImportError:
        course_module = None
    if course_module is not None:
        return course_module.find_unit(course, unit)
    for entry in (course.outline() or {}).get("units", []):
        if entry.get("id") == unit:
            return entry
    from mcp.server.mcpserver.exceptions import ToolError
    raise ToolError(f"大纲中没有单元 {unit!r}，请先用 outline_save 保存大纲。")


def _in_unit(entry: dict, sid: str, printed: str, index: dict) -> bool:
    for source in [entry.get("pages", {}), *entry.get("extra_sources", [])]:
        if source.get("sid") != sid:
            continue
        if "printed" not in source and "pdf" not in source:
            return True
        try:
            lo, hi = labels.resolve_range(index, source)
            if lo <= labels.printed_to_pdf(index, printed) <= hi:
                return True
        except (ValueError, TypeError):
            continue
    return False


def _katex(segments: list[dict], errors: list[str], warnings: list[str]) -> None:
    if not segments:
        return
    try:
        node = shutil.which("node")
        if not node:
            raise RuntimeError("未安装 node")
        if not paths.KATEX_LINT.is_file():
            raise RuntimeError("缺少 viewer/scripts/katex-lint.mjs")
        if not (paths.KATEX_LINT.parent.parent / "node_modules" / "katex").is_dir():
            raise RuntimeError("缺少 viewer/node_modules/katex，请先运行 npm install")
        proc = subprocess.run(
            [node, str(paths.KATEX_LINT)],
            input=json.dumps([{"tex": s["tex"], "display": s["display"]} for s in segments]),
            capture_output=True, text=True, encoding="utf-8", timeout=20, check=True,
        )
        results = json.loads(proc.stdout)
        if not isinstance(results, list) or any(
            not isinstance(row, dict) or not isinstance(row.get("i"), int)
            or not 0 <= row["i"] < len(segments) or "error" not in row
            or row["error"] is not None and not isinstance(row["error"], str)
            for row in results
        ):
            raise ValueError("KaTeX 校验脚本返回格式不正确")
        for row in results:
            if row["error"]:
                segment = segments[row["i"]]
                field = f"组件 {segment['field']}：" if "field" in segment else ""
                errors.append(f"L{segment['line']}: {field}KaTeX 公式解析失败：{row['error']}")
    except (OSError, ValueError, subprocess.SubprocessError, RuntimeError) as exc:
        warnings.append(f"L{segments[0]['line']}: 未做 KaTeX 校验：{exc}")


def _scan_math(prose: str, line_at, errors: list[str], warnings: list[str], *, tables: bool = True) -> list[dict]:
    """找出 $…$ / $$…$$ 片段并检查定界符；返回待 KaTeX 校验的片段。"""
    for match in re.finditer(r"\\[()\[\]]", prose):
        if not _escaped(prose, match.start()):
            errors.append(f"L{line_at(match.start())}: 不支持 {match[0]} 数学定界符，请使用 $…$ / $$…$$。")
    segments = []
    i = 0
    while i < len(prose):
        if prose[i] != "$" or _escaped(prose, i):
            i += 1
            continue
        display = prose.startswith("$$", i)
        start = i
        width = 2 if display else 1
        if not display and (i + 1 == len(prose) or prose[i + 1].isspace()):
            i += 1
            continue
        end = i + width
        while end < len(prose):
            if prose[end] == "$" and not _escaped(prose, end):
                if display and prose.startswith("$$", end):
                    break
                if not display and not prose.startswith("$$", end) and not prose[end - 1].isspace() and (
                    end + 1 == len(prose) or not prose[end + 1].isdigit()
                ):
                    break
            if not display and prose[end] == "\n":
                break
            end += 1
        closed = end < len(prose) and prose[end] == "$"
        if display and not closed:
            errors.append(f"L{line_at(start)}: $$ 显示公式未闭合，请补上结束的 $$。")
            break
        currency = not display and re.match(r"\d+(?:[.,]\d+)*\s+(?:元|美元|人民币|USD\b|dollars?\b|and\b)", prose[start + 1:])
        if currency or not display and not closed and re.match(r"\d", prose[start + 1:]):
            warnings.append(f"L{line_at(start)}: 此处 $ 可能表示金额，请写成 \\$，避免误识别为公式。")
        if closed:
            tex = prose[start + width:end]
            segments.append({"tex": tex, "display": display, "line": line_at(start)})
            # A GFM row has a pipe before or after its math (often outer pipes).
            line_start = prose.rfind("\n", 0, start) + 1
            line_end = prose.find("\n", end + width)
            line_end = len(prose) if line_end == -1 else line_end
            outside = prose[line_start:start] + prose[end + width:line_end]
            if tables and "|" in tex and "|" in outside:
                warnings.append(f"L{line_at(start)}: GFM 表格内的公式含 |，请改用 \\vert 或 \\mid，避免拆分表格列。")
            i = end + width
        else:
            i += 1
    return segments


# JSON reads "\frac" as form feed + "rac", "\times" as tab + "imes", "\neq" as newline + "eq".
_JSON_ESCAPE_TRAP = re.compile(
    r"[\b\f\t\r]|\n(?:abla|e|eq|eg|u|ot|otin|mid|exists|subset|subseteq|supseteq|leq|geq|parallel|warrow|earrow|ewline)(?![A-Za-z])")


def _widget_texts(obj: dict, *, is_figure: bool = False) -> list[tuple[str, str]]:
    """组件里按 Markdown + KaTeX 渲染的字段。"""
    fields = ("prompt", "reveal", "title", "caption") if is_figure else ("prompt", "reveal", "title")
    texts = [(key, obj[key]) for key in fields if isinstance(obj.get(key), str)]
    for n, choice in enumerate(obj.get("choices") or []):
        if isinstance(choice, dict) and isinstance(choice.get("text"), str):
            texts.append((f"choices[{n}].text", choice["text"]))
    return texts


def _lint_widget_math(obj: dict, line: int, errors: list[str], warnings: list[str], *, is_figure: bool = False) -> list[dict]:
    def check_json_escapes(field: str, text: str) -> None:
        # Checked on the whole field: a swallowed "\n…" also breaks the $…$ pairing itself.
        if _JSON_ESCAPE_TRAP.search(text):
            errors.append(f"L{line}: 组件 {field} 里有被 JSON 转义吞掉的 TeX 反斜杠（\"\\frac\" 会被读成换页符 + rac），"
                          "JSON 字符串中的反斜杠要写两次：\"\\\\frac\"。")

    segments = []
    for field, text in _widget_texts(obj, is_figure=is_figure):
        # Widget strings are never table rows; \|v\| norms must not trip the table check.
        found = _scan_math(text, lambda i: line, errors, warnings, tables=False)
        if is_figure:
            for segment in found:
                segment["field"] = field
        check_json_escapes(field, text)
        segments += found
    if is_figure:
        for group in ("items", "params", "readouts"):
            for i, entry in enumerate(obj.get(group, [])):
                for key in ("label", "tex"):
                    if key in entry:
                        field = f"{group}[{i}].{key}"
                        check_json_escapes(field, entry[key])
                        segments.append({"tex": entry[key], "display": False, "line": line, "field": field})
    return segments


def lint_markdown(course, md: str, *, unit: str | None = None, kind: str = "lesson") -> dict:
    """检查数学、组件和印刷页引用，返回带源码行号的中文错误与警告。"""
    errors: list[str] = []
    warnings: list[str] = []
    prose = _prose(md)
    line_at = lambda i: prose.count("\n", 0, i) + 1
    segments = _scan_math(prose, line_at, errors, warnings)
    ids = set()
    for widget_type, obj, error, line in extract_widgets(md):
        if kind == "transcript":
            errors.append(f"L{line}: 转录文本不允许 widget 组件围栏。")
            continue
        if error is not None or obj is None:
            errors.append(f"L{line}: {error or '组件 JSON 必须是一个对象'}")
            continue
        schema_errors = schemas.validate_widget(widget_type, obj)
        errors.extend(f"L{line}: 组件不符合 schema：{error}" for error in schema_errors)
        wid = obj.get("id")
        if widget_type != "figure":
            segments += _lint_widget_math(obj, line, errors, warnings)
        elif not schema_errors:
            errors.extend(f"L{line}: 图 {wid}：{message}" for message in figure.check(obj))
            segments += _lint_widget_math(obj, line, errors, warnings, is_figure=True)
        if isinstance(wid, str):
            if wid in ids:
                errors.append(f"L{line}: 组件 id {wid!r} 重复，请使用唯一 id。")
            ids.add(wid)
    _katex(segments, errors, warnings)
    entry = _unit(course, unit) if unit and kind == "lesson" else None
    linked = []
    for match in re.finditer(r"\[[^\]\n]*\]\(\s*(cite:[^\s)]+)\s*\)", prose):
        linked.append((match.start(1), match.end(1)))
        url = unquote(match[1][5:])
        line = line_at(match.start())
        try:
            sid, printed = url.split("/", 1)
            course.material(sid)
            index = course.index(sid)
            labels.printed_to_pdf(index, printed)
        except Exception as exc:
            errors.append(f"L{line}: 引用 {match[1]} 无法解析：{exc}")
            continue
        if entry and course.kind == "course" and not _in_unit(entry, sid, printed, index):
            warnings.append(f"L{line}: 引用 {match[1]} 超出本单元印刷页范围及 extra_sources。")
    for match in re.finditer(r"cite:[^\s)>]+", prose):
        if not any(lo <= match.start() < hi for lo, hi in linked):
            warnings.append(f"L{line_at(match.start())}: cite: 地址应写在 Markdown 链接中，例如 [出处](cite:材料id/印刷页)。")
    return {"errors": errors, "warnings": warnings}
