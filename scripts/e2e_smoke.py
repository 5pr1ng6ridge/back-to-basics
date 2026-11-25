"""End-to-end smoke test: drive the real study-mcp over stdio against a real textbook PDF.

    cd harness/server && uv run python ../scripts/e2e_smoke.py <textbook.pdf> <empty vault dir> [--keep]

Builds a vault, ingests the PDF, saves an outline, a transcript and a lesson, exercises
the viewer HTTP API in the same server process, grading, notes, SRS and hooks.
Assumes the Strang 5th-edition Chinese scan (printed page = PDF page - 20).
With --keep the server (and its viewer) stays up until Enter is pressed.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import urllib.request
from urllib.parse import urlsplit
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER_BIN = Path(sys.executable).parent
SID = "strang-ila"
EXPECTED_TOOLS = """
vault_init course_create course_open course_get outline_get outline_save progress_update
source_ingest source_set_labels source_toc page_resolve page_image
page_text transcript_save transcript_status text_search
lesson_save lesson_get attempt_record attempts_pending
math_check math_compute note_upsert note_get note_find moc_regen home_update log_append
srs_add srs_due srs_review
vault_upgrade source_attach source_list course_list material_map_get material_map_save
outline_coverage concept_status topic_create question_add question_list question_close
"""
results: list[tuple[bool, str]] = []


def check(ok: bool, what: str, extra: object = "") -> None:
    results.append((bool(ok), what))
    print(f"{'PASS' if ok else 'FAIL'}  {what}" + (f"  — {extra}" if extra not in ("", None) else ""))


async def call(session: ClientSession, name: str, **args):
    res = await session.call_tool(name, args)
    texts = [c.text for c in res.content if getattr(c, "type", "") == "text"]
    data = None
    if texts:
        try:
            data = json.loads(texts[0])
        except json.JSONDecodeError:
            data = texts[0]
    return bool(res.is_error), data, res


_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def http(method: str, url: str, body: dict | None = None) -> tuple[int, bytes, str]:
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with _opener.open(req, timeout=30) as r:
            return r.status, r.read(), r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers.get("Content-Type", "")


OUTLINE = f"""\
v: 1
course: {SID}
units:
  - id: u1.1
    title: 向量与线性组合
    chapter: 第 1 章 向量引论
    sections: ["1.1"]
    pages: {{sid: {SID}, printed: [2, 11]}}
    objectives: ["能把 cv+dw 画成首尾相接的两个向量", "能判断 b 是否是 v、w 的线性组合"]
    concepts: [linear-combination]
    exercises: [{{ref: "1.1#1", printed: 9, kind: compute, difficulty: 1}}]
    widgets: [lincomb2d]
    est_minutes: 60
  - id: u2.4
    title: 矩阵运算的规则
    chapter: 第 2 章 线性方程组的求解
    sections: ["2.4"]
    pages: {{sid: {SID}, printed: [74, 87]}}
    prereqs: [u1.1]
    objectives: ["能用四种方式计算 AB"]
    concepts: [matrix-multiplication]
"""

TRANSCRIPT_P98 = r"""当 $\boldsymbol{A}$ 和 $\boldsymbol{B}$ 不是方阵时, $\boldsymbol{AB}$ 与 $\boldsymbol{BA}$ 即使都有意义也不同型. 例如,

$$
\boldsymbol{AB}=\begin{bmatrix}0&0\\1&0\end{bmatrix}\begin{bmatrix}0&1\\0&0\end{bmatrix}=\begin{bmatrix}0&0\\0&1\end{bmatrix}.
$$

### 分块矩阵及其乘法运算

$$
\boldsymbol{A}=\left[\begin{array}{cc|cc|cc}
1&0&1&0&1&0\\
0&1&0&1&0&1\\
\hline
1&0&1&0&1&0\\
0&1&0&1&0&1
\end{array}\right]=\begin{bmatrix}\boldsymbol{I}&\boldsymbol{I}&\boldsymbol{I}\\\boldsymbol{I}&\boldsymbol{I}&\boldsymbol{I}\end{bmatrix}.
$$
"""

LESSON = f"""# u1.1 向量与线性组合

**目标**：能把 $c\\boldsymbol{{v}}+d\\boldsymbol{{w}}$ 画出来。 · 课本 [§1.1 p.2](cite:{SID}/2)

## 1 热身：两个数相加

```widget:quiz
{{"v":1,"id":"q1","prompt":"$2x+4y=2,\\\\ 4x+9y=8$ 的乘数 $\\\\ell_{{21}}$ 是多少？","kind":"numeric"}}
```

## 2 直觉：调系数到达 b

```widget:predict
{{"v":1,"id":"p1","prompt":"$\\\\boldsymbol{{b}}=(4,1)$ 能到达吗？","kind":"mcq","choices":[{{"id":"a","text":"能"}},{{"id":"b","text":"不能"}}],"reveal":"能：$2\\\\boldsymbol{{v}}+\\\\boldsymbol{{w}}$。"}}
```

```widget:lincomb2d
{{"v":1,"id":"lc1","vectors":[{{"name":"\\\\boldsymbol{{v}}","value":[1,1]}},{{"name":"\\\\boldsymbol{{w}}","value":[2,-1]}}],"target":[4,1],"submit":true}}
```
"""

APPEND = """## 3 例题：消元

```widget:rowreduce
{"v":1,"id":"el1","A":[[2,4,-2],[4,9,-3],[-2,-3,7]],"b":[2,8,10],"goal":"upper","submit":true}
```
"""


async def main(pdf: Path, vault: Path, keep: bool) -> None:
    if vault.exists() and any(vault.iterdir()):
        raise SystemExit("Use a new or empty test vault; existing learning data must not be overwritten.")
    vault.mkdir(parents=True, exist_ok=True)
    params = StdioServerParameters(command=str(SERVER_BIN / "study-mcp"), cwd=str(vault),
                                   env={**os.environ, "PYTHONUTF8": "1"})
    async with stdio_client(params) as (read, write), ClientSession(read, write) as s:
        await s.initialize()
        tools = {t.name for t in (await s.list_tools()).tools}
        expected_tools = set(EXPECTED_TOOLS.split())
        check(tools == expected_tools, f"{len(tools)} tools registered",
              {"missing": sorted(expected_tools - tools), "extra": sorted(tools - expected_tools)})

        err, d, _ = await call(s, "vault_init", root=str(vault))
        check(not err and (vault / "AGENTS.md").is_file() and (vault / ".study" / "vault.yaml").is_file(), "vault_init", d if err else "")
        err, d, _ = await call(s, "course_create", id=SID, title="线性代数导论（Strang）")
        check(not err, "course_create", d if err else "")
        err, d, _ = await call(s, "source_ingest", sid=SID, pdf_path=str(pdf), title="线性代数导论", short="Strang")
        check(not err and d.get("page_count") == 634, "source_ingest 634 pages", d if err else d.get("labels"))
        check((vault / "来源" / f"{SID}.pdf").is_file(), "PDF copied into 来源/")

        err, d, _ = await call(s, "source_toc", sid=SID, max_level=2)
        sec = {e.get("section"): e for e in (d or {}).get("toc", [])} if not err else {}
        check(sec.get("2.3", {}).get("pdf") == 81 and str(sec.get("2.3", {}).get("printed")) == "61", "TOC §2.3 → pdf 81 / printed 61", sec.get("2.3"))
        check("3.1" in sec and "6.2" in sec, "sections 3.1 and 6.2' parsed")

        err, d, _ = await call(s, "page_resolve", sid=SID, printed=78)
        check(not err and d.get("pdf") == 98 and d.get("section") == "2.4", "page_resolve printed 78", d)
        err, d, res = await call(s, "page_image", sid=SID, printed=78)
        path = (d or {}).get("pages", [{}])[0].get("path") if isinstance(d, dict) else None
        check(not err and path and Path(path).is_file(), "page_image renders PNG", path)

        err, d, _ = await call(s, "outline_save", yaml_text=OUTLINE)
        check(not err and d.get("ok"), "outline_save", d)
        err, d, _ = await call(s, "outline_save", yaml_text=OUTLINE.replace("prereqs: [u1.1]", "prereqs: [u9.9]"))
        check(not err and not d.get("ok") and d.get("errors"), "outline_save rejects unknown prereq")

        err, d, _ = await call(s, "transcript_save", sid=SID, pdf=98, markdown=TRANSCRIPT_P98, model="haiku")
        check(not err and d.get("ok"), "transcript_save (real KaTeX lint)", d)
        err, d, _ = await call(s, "transcript_save", sid=SID, pdf=99, markdown=r"坏公式 \(x\) 与 $\frac{1}{$", model="x")
        check(not err and not d.get("ok") and len(d.get("errors", [])) >= 2, "transcript_save rejects bad math", d.get("errors"))
        err, d, _ = await call(s, "page_text", sid=SID, printed=78)
        check(not err and "分块矩阵" in json.dumps(d, ensure_ascii=False), "page_text returns transcript")
        err, d, _ = await call(s, "text_search", query="分块 矩阵")
        check(not err and any(r.get("pdf") == 98 for r in d.get("results", d if isinstance(d, list) else [])), "text_search whitespace-insensitive")

        keys = {"q1": {"kind": "numeric", "expected": "2"}, "p1": {"kind": "predict", "expected": "a"},
                "lc1": {"kind": "vector", "expected": ["2", "1"]}}
        err, d, _ = await call(s, "lesson_save", unit="u1.1", markdown=LESSON, keys=keys)
        check(not err and d.get("ok"), "lesson_save replace", d)
        url = (d or {}).get("url")
        err, d, _ = await call(s, "lesson_save", unit="u1.1", markdown=APPEND, mode="append")
        check(not err and d.get("ok"), "lesson_save append", d)
        err, d, _ = await call(s, "lesson_save", unit="u1.1", markdown="## 4 坏\n\n\\(x\\)\n\n```widget:quiz\n{\"v\":1,\"id\":\"q9\",\"prompt\":\"?\",\"kind\":\"numeric\"}\n```\n", mode="append")
        check(not err and not d.get("ok"), "lesson_save rejects bad lesson + quiz without key", d.get("errors"))

        err, d, _ = await call(s, "course_get")
        base = (d or {}).get("viewer")
        check(not err and base, "course_get starts viewer", d.get("viewer_error") if isinstance(d, dict) else d)
        check(url and url.endswith("#/lesson/u1.1"), "lesson url", url)

        if base:
            course_base = base.rstrip("/")
            parts = urlsplit(base)
            base = f"{parts.scheme}://{parts.netloc}"
            st, body, _ = http("GET", base + "/health")
            check(st == 200 and json.loads(body)["version"] == "0.2.0" and "course" not in json.loads(body), "GET /health")
            st, body, _ = http("GET", base + "/api/courses")
            check(st == 200 and SID in {c["id"] for c in json.loads(body)["courses"]}, "GET /api/courses")
            st, body, _ = http("GET", base + f"/api/materials/{SID}")
            material = json.loads(body)
            check(st == 200 and len(material.get("sizes", [])) == 634 and material["printed"][97] == "78", "GET /api/materials labels + sizes")
            st, body, _ = http("GET", course_base + "/api/course")
            check(st == 200 and len(json.loads(body)["units"]) == 2, "GET /api/course")
            st, body, _ = http("GET", course_base + "/api/lesson/u1.1")
            md = json.loads(body).get("md", "")
            check(st == 200 and "rowreduce" in md and "expected" not in body.decode("utf-8"), "GET /api/lesson (no key leak)")
            st, body, _ = http("GET", base + f"/api/resolve/{SID}/78")
            check(st == 200 and json.loads(body)["pdf"] == 98, "GET /api/resolve")
            st, body, ct = http("GET", base + f"/api/page/{SID}/98.png")
            check(st == 200 and body[:4] == b"\x89PNG", "GET /api/page png", ct)
            st, body, ct = http("GET", base + "/")
            check(st == 200 and b"<div id=\"root\"" in body, "GET / serves built viewer", ct)
            st, body, _ = http("POST", course_base + "/api/attempt", {"unit": "u1.1", "item": "q1", "kind": "numeric", "answer": "3"})
            check(st == 200 and json.loads(body)["verdict"] == "incorrect" and "2" not in (json.loads(body).get("detail") or ""), "POST attempt wrong → incorrect, no leak", body.decode())
            st, body, _ = http("POST", course_base + "/api/attempt", {"unit": "u1.1", "item": "q1", "kind": "numeric", "answer": "4/2"})
            check(st == 200 and json.loads(body)["verdict"] == "correct", "POST attempt 4/2 → correct")
            st, body, _ = http("POST", course_base + "/api/attempt", {"unit": "u1.1", "item": "lc1", "kind": "vector", "answer": ["2", "1"]})
            check(st == 200 and json.loads(body)["verdict"] == "correct", "POST lincomb2d hit → correct")
            st, body, _ = http("POST", course_base + "/api/attempt", {"unit": "u1.1", "item": "nope", "kind": "numeric", "answer": "1"})
            check(st == 400, "POST unknown item → 400", st)
            st, body, _ = http("GET", course_base + "/api/attempts/u1.1")
            restored = json.loads(body).get("items", {})
            check(st == 200 and restored.get("q1", {}).get("answer") == "4/2" and restored["q1"]["count"] == 2,
                  "GET /api/attempts restores viewer submissions")

        hook = SERVER_BIN / "study-hook"
        out = subprocess.run([str(hook), "prompt-submit"], input=json.dumps({"cwd": str(vault), "hook_event_name": "UserPromptSubmit", "session_id": "e2e", "prompt": "hi"}),
                             capture_output=True, text=True, encoding="utf-8", timeout=30)
        check(out.returncode == 0 and "q1" in out.stdout, "hook prompt-submit injects new submissions", out.stdout[:160] or out.stderr[:200])
        err, d, _ = await call(s, "attempts_pending")
        check(not err and len(d.get("attempts", [])) == 3, "attempts_pending retrieves all full answers after hook preview", d if err else "")

        err, d, _ = await call(s, "attempt_record", unit="u1.1", item="chat1", kind="vector", answer="[-1, 2, 2]", expected=["-1", "2", "2"])
        check(not err and d.get("verdict") == "correct", "attempt_record via chat", d)
        err, d, _ = await call(s, "math_compute", op="elim", A=[[2, 4, -2], [4, 9, -3], [-2, -3, 7]], b=[2, 8, 10])
        check(not err and d.get("c") == ["2", "4", "8"], "math_compute elim (Strang 2.2)")

        err, d, _ = await call(s, "progress_update", unit="u1.1", anchor="2 直觉：调系数到达 b", step="intuition", note="会画 cv+dw，还没理解 span")
        check(not err and d.get("bookmark", {}).get("anchor"), "progress_update bookmark", d)

        err, d, _ = await call(s, "note_upsert", kind="concept", id="linear-combination", title="线性组合",
                               sections={"一句话直觉": "把向量按比例缩放后首尾相接。", "形式定义": "$c\\boldsymbol{v}+d\\boldsymbol{w}$。"},
                               cites=[{"sid": SID, "printed": 2}])
        note_path = vault / d["path"] if not err else None
        check(not err and note_path and note_path.is_file(), "note_upsert create", d)
        if note_path:
            text = note_path.read_text(encoding="utf-8")
            check("[[strang-ila.pdf#page=22|" in text, "note cites → Obsidian #page link")
            mine = "我认为线性组合就是……  \n（用户手写，含尾随空格）  "
            text = text.replace("%% 用自己的话写…… %%", mine)
            note_path.write_bytes(text.encode("utf-8"))
            err, d, _ = await call(s, "note_upsert", kind="concept", id="linear-combination", title="线性组合",
                                   sections={"我容易误解的点": "- 系数可以是负数。", "我的理解": "AI 试图改写"})
            after = note_path.read_text(encoding="utf-8")
            check(not err and mine in after and "AI 试图改写" not in after, "我的理解 preserved byte-exact", d.get("warnings") if isinstance(d, dict) else d)
            check("understanding: submitted" in after, "understanding auto → submitted")

        err, d, _ = await call(s, "srs_add", note="linear-combination", types=["explain", "recall"])
        check(not err, "srs_add", d)
        err, d, _ = await call(s, "srs_due", limit=10)
        cards = d.get("cards", d if isinstance(d, list) else []) if not err else []
        check(len(cards) == 2, "srs_due → 2 cards", d)
        if cards:
            err, d, _ = await call(s, "srs_review", card=cards[0]["card"] if "card" in cards[0] else cards[0]["id"], rating="good")
            check(not err, "srs_review good", d)

        for name, args in (("moc_regen", {}), ("home_update", {}), ("log_append", {"markdown": "**学了什么**：e2e", "unit": "u1.1"})):
            err, d, _ = await call(s, name, **args)
            check(not err, name, d if err else "")
        home = (vault / "00-home.md").read_text(encoding="utf-8")
        check("u1.1" in home and "<!-- study:home:start -->" in home, "home shows bookmark")
        check(any((vault / "40-课程").rglob("MOC.md")), "MOC written")

        out = subprocess.run([str(hook), "session-start"], input=json.dumps({"cwd": str(vault), "hook_event_name": "SessionStart", "session_id": "e2e", "source": "startup"}),
                             capture_output=True, text=True, encoding="utf-8", timeout=30)
        check(out.returncode == 0 and "u1.1" in out.stdout, "hook session-start resume context", out.stdout[:200] or out.stderr[:200])
        out = subprocess.run([str(hook), "guard"], input=json.dumps({"cwd": str(vault), "hook_event_name": "PreToolUse", "tool_name": "Write",
                                                                     "tool_input": {"file_path": str(vault / ".study" / SID / "progress.json")}}),
                             capture_output=True, text=True, encoding="utf-8", timeout=30)
        check(out.returncode == 0 and '"deny"' in out.stdout, "hook guard denies .study writes")

        if keep and base:
            print(f"\nviewer: {url}\nPress Enter to stop.")
            await asyncio.get_running_loop().run_in_executor(None, sys.stdin.readline)

    failed = [w for ok, w in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} passed" + (f"; failed: {failed}" if failed else ""))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]), Path(sys.argv[2]), "--keep" in sys.argv))
