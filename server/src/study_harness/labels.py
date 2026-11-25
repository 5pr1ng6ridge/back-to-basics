"""Printed page <-> PDF page mapping and citation labels. Pure functions over an index.json dict.

Agents only ever cite printed pages; links with #page=<pdf index> are generated here.
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import Any

_ROMAN = [(1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"),
          (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")]


def to_roman(n: int) -> str:
    out = []
    for value, sym in _ROMAN:
        while n >= value:
            out.append(sym)
            n -= value
    return "".join(out)


def from_roman(s: str) -> int | None:
    s = s.strip().lower()
    if not s or not re.fullmatch(r"[mdclxvi]+", s):
        return None
    vals = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100, "d": 500, "m": 1000}
    total = 0
    for i, ch in enumerate(s):
        v = vals[ch]
        if i + 1 < len(s) and vals[s[i + 1]] > v:
            total -= v
        else:
            total += v
    return total if to_roman(total) == s else None


def pdf_to_printed(index: dict[str, Any], pdf: int) -> str | None:
    for r in index.get("labels", []):
        lo, hi = r["pdf"]
        if lo <= pdf <= hi:
            style = r["style"]
            if style == "none":
                return None
            n = r.get("start", 1) + (pdf - lo)
            return r.get("prefix", "") + (to_roman(n) if style == "roman" else str(n))
    return None


def printed_to_pdf(index: dict[str, Any], printed: int | str) -> int:
    """Raises ValueError if the printed label does not exist in this material.

    A range may carry a prefix (e.g. "2-" for volume 2 of a multi-volume scan whose
    page numbers restart), so "2-45" and "45" are different labels.
    """
    s = str(printed).strip()
    for r in index.get("labels", []):
        if r["style"] == "none":
            continue
        prefix = r.get("prefix", "")
        if prefix:
            if not s.startswith(prefix):
                continue
            body = s[len(prefix):]
        else:
            body = s
        if r["style"] == "arabic":
            if not body.isdigit():
                continue
            n = int(body)
        else:
            n = from_roman(body)
            if n is None:
                continue
        lo, hi = r["pdf"]
        pdf = lo + (n - r.get("start", 1))
        if lo <= pdf <= hi:
            return pdf
    if not s:
        raise ValueError(f"无法识别的页码 {printed!r}")
    raise ValueError(f"印刷页 {printed} 不在本材料的页码范围内")


def resolve_range(index: dict[str, Any], source: dict[str, Any]) -> tuple[int, int]:
    """PDF index range of a {printed: [a, b]} or {pdf: [a, b]} page range; ValueError if invalid."""
    if source.get("pdf") is not None:
        lo, hi = (int(v) for v in source["pdf"])
        if not 1 <= lo <= hi <= index["page_count"]:
            raise ValueError(f"PDF 页区间 {source['pdf']} 须满足 1 ≤ 起 ≤ 止 ≤ {index['page_count']}")
        return lo, hi
    if source.get("printed") is None:
        raise ValueError("页码区间须提供 printed 或 pdf")
    a, b = source["printed"]
    lo, hi = printed_to_pdf(index, a), printed_to_pdf(index, b)
    if lo > hi:
        raise ValueError(f"印刷页区间 {a}–{b} 的起点在终点之后")
    return lo, hi


# (?!\d) instead of \b: CJK characters are \w, so "3.1向量空间" has no word boundary after "1".
_SECTION_RE = re.compile(r"^\s*(?:§\s*)?(\d+(?:\.\d+)+)(?![\d.]*\d)")
_CHAPTER_RE = re.compile(r"^\s*第\s*(\d+)\s*章|^\s*(?:Chapter|CHAPTER)\s+(\d+)(?!\d)")


def parse_section(title: str) -> str | None:
    """'2.3 消元的矩阵表示' -> '2.3'; '第 2 章 线性方程组的求解' -> '2'."""
    m = _SECTION_RE.match(title)
    if m:
        return m.group(1)
    m = _CHAPTER_RE.match(title)
    if m:
        return m.group(1) or m.group(2)
    return None


def section_for_pdf(index: dict[str, Any], pdf: int) -> str | None:
    """Deepest numbered TOC entry starting at or before pdf."""
    best: tuple[int, int, str] | None = None  # (start pdf, level, section)
    for e in index.get("toc", []):
        if e["pdf"] > pdf:
            continue
        sec = e.get("section") or parse_section(e["title"])
        if not sec:
            continue
        key = (e["pdf"], e["level"], sec)
        if best is None or (key[0], key[1]) >= (best[0], best[1]):
            best = key
    return best[2] if best else None


def cite_label(material: dict[str, Any], index: dict[str, Any], printed: int | str) -> str:
    """'Strang §2.3 p.78'"""
    pdf = printed_to_pdf(index, printed)
    short = material.get("short") or material.get("title") or material.get("id", "")
    sec = section_for_pdf(index, pdf)
    parts = [short]
    if sec:
        parts.append(f"§{sec}")
    parts.append(f"p.{printed}")
    return " ".join(p for p in parts if p)


def obsidian_link(material: dict[str, Any], index: dict[str, Any], printed: int | str) -> str:
    """'[[strang-ila.pdf#page=98|Strang §2.3 p.78]]' — Obsidian opens the PDF at that page."""
    pdf = printed_to_pdf(index, printed)
    filename = PurePosixPath(material.get("pdf") or index["pdf"]).name
    return f"[[{filename}#page={pdf}|{cite_label(material, index, printed)}]]"
