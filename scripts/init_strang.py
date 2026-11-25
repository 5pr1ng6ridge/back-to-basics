"""Create a fresh Strang learning vault through MCP, with no fabricated learner data.

uv run --directory server python ../scripts/init_strang.py <textbook.pdf> <new vault>
The supplied scan must be the 634-page fifth-edition Chinese translation.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from study_harness.store import dumps_yaml

SID = "strang-ila"
EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
GOALS = {
    "1.1": ["按分量计算向量加法与数乘", "用几何图解释线性组合"],
    "1.2": ["计算长度、点积和夹角", "用点积判断正交"],
    "1.3": ["把矩阵乘向量解释为列的线性组合", "连接矩阵形式与方程组"],
    "2.1": ["用行图和列图解释同一个方程组", "区分唯一解、无解与多解"],
    "2.2": ["用主元与乘数完成高斯消元和回代", "解释何时需要交换行"],
    "2.3": ["用消元矩阵表示行操作", "解释矩阵乘法的先后次序"],
    "2.4": ["核对矩阵乘积的维数", "比较按行、按列和按元素计算乘积"],
    "2.5": ["解释可逆矩阵的意义", "用增广矩阵计算并验证逆矩阵"],
    "2.6": ["把消元乘数组织成 L 并验证 A=LU", "用三角方程组求解 Ax=b"],
    "2.7": ["正确使用转置的运算规则", "用置换矩阵表达交换行"],
}


def outline_from_toc(toc: list[dict]) -> dict:
    chapters = [e for e in toc if e.get("level") == 1 and str(e.get("section", "")).isdigit()]
    appendix = next(e["pdf"] for e in toc if e["title"].startswith("附录"))
    units = []
    previous = None
    for ci, chapter in enumerate(chapters):
        chapter_no = int(chapter["section"])
        end = chapters[ci + 1]["pdf"] if ci + 1 < len(chapters) else appendix
        entries = [e for e in toc if e.get("level") == 2 and str(e.get("section", "")).startswith(f"{chapter_no}.")] if chapter_no <= 2 else [chapter]
        for i, entry in enumerate(entries):
            section = entry["section"]
            uid = f"u{section}"
            stop = entries[i + 1]["pdf"] if i + 1 < len(entries) else end
            title = entry["title"].split(" ", 1)[-1] if chapter_no <= 2 else chapter["title"]
            unit = {
                "id": uid, "title": title, "chapter": chapter["title"],
                "detail": "fine" if chapter_no <= 2 else "coarse",
                "sections": [section], "pages": {"sid": SID, "printed": [int(entry["printed"]), stop - 21]},
                "prereqs": [previous] if previous else [],
                "objectives": GOALS.get(section, ["开始本章前，依据课本细化单元与目标"]),
            }
            if section == "1.1":
                unit.update(concepts=["linear-combination"], widgets=["predict", "quiz", "lincomb2d"])
            if section == "2.2":
                unit.update(concepts=["gaussian-elimination"], widgets=["quiz", "rowreduce"])
            units.append(unit)
            previous = uid
    return {"v": 1, "course": SID, "units": units}


async def main(pdf: Path, vault: Path) -> None:
    if not pdf.is_file():
        raise SystemExit(f"PDF not found: {pdf}")
    if vault.exists() and any(vault.iterdir()):
        raise SystemExit("Target must be a new or empty folder; existing vaults are never overwritten.")
    vault.mkdir(parents=True, exist_ok=True)
    params = StdioServerParameters(command=str(Path(sys.executable).parent / "study-mcp"),
                                   cwd=str(vault), env={**os.environ, "PYTHONUTF8": "1"})
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()

        async def call(name, **args):
            result = await session.call_tool(name, args)
            data = json.loads(next(c.text for c in result.content if c.type == "text"))
            if result.is_error or isinstance(data, dict) and data.get("ok") is False:
                raise RuntimeError(f"{name}: {data}")
            print(f"OK {name}", flush=True)
            return data

        await call("vault_init", root=str(vault))
        await call("course_create", id=SID, title="线性代数导论（Strang）", rigor="undergrad", language="zh")
        source = await call("source_ingest", sid=SID, pdf_path=str(pdf), title="线性代数导论（第5版）", short="Strang")
        if source["page_count"] != 634:
            raise RuntimeError("Expected the 634-page Chinese scan; stopped before preparing outline.")
        for printed in (2, 78, 280, 380):
            page = await call("page_resolve", sid=SID, printed=printed)
            if page["pdf"] != printed + 20:
                raise RuntimeError("Unexpected page mapping; review source labels before proceeding.")
        toc = (await call("source_toc", sid=SID))["toc"]
        outline = outline_from_toc(toc)
        await call("outline_save", yaml_text=dumps_yaml(outline))
        # These values are exact computations on the displayed vectors, not learner responses.
        for expression, expected in ((["1+2", "1+3"], ["3", "4"]), (["-2*1", "-2*1"], ["-2", "-2"])):
            check = await call("math_check", kind="vector", answer=expression, expected=expected)
            if check["ok"] is not True:
                raise RuntimeError("Warmup key validation failed")
        lesson = await call("lesson_save", unit="u1.1", markdown=(EXAMPLES / "strang-first-step.md").read_text(encoding="utf-8"),
                            keys={"warmup-add": {"kind": "vector", "expected": ["3", "4"]},
                                  "warmup-scale": {"kind": "vector", "expected": ["-2", "-2"]}})
        await call("progress_update", unit="u1.1", anchor="1 热身：把两个分量分别算清楚", step="warmup",
                   note="开课入口已准备，尚未作答；大纲为可调整草案，不代表已掌握任何单元。")
        await call("moc_regen")
        await call("home_update")
        lines = ["# 线性代数导论：课程大纲草案", "", "前两章按节细化，后十章先按章保留位置。先沿课本顺序推进，前置关系用于导航；可以根据已有基础调整。下表均为印刷页码。", "", "| 单元 | 内容 | 页码 |", "|---|---|---|"]
        lines += [f"| {u['id']} | {u['title']} | {u['pages']['printed'][0]}–{u['pages']['printed'][1]} |" for u in outline["units"]]
        lines += ["", "第一步是 §1.1 热身。课程尚无作答、学习评分、复习卡片或代写的个人理解。教材按需转写；OCR 文字层可用于定位，公式需要对照页面核实。", ""]
        (vault / "课程大纲.md").write_text("\n".join(lines), encoding="utf-8")
        print(json.dumps({"root": str(vault), "units": len(outline["units"]), "lesson": lesson["url"]}, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()))
