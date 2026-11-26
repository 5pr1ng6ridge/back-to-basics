import json
import sys
import subprocess

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from starlette.testclient import TestClient

from study_harness import hooks_cli, nodes, notes, store, viewer_http


def write_note(study, folder, title, fields, body):
    front = {"id": fields.pop("id"), "kind": fields.pop("kind", "concept"), "title": title, **fields}
    text = "---\n" + store.dumps_yaml(front) + "---\n\n# " + title + "\n\n" + body
    path = study.root / folder / f"{title}.md"
    store.atomic_write_text(path, text)
    return path


@pytest.fixture
def graph_vault(vault):
    write_note(vault, "10-概念与定理", "逆矩阵", {"id": "inverse-matrix", "aliases": ["A^{-1}"], "prereqs": ["matrix-mult"]},
               "## 一句话直觉\n\n能把 $A$ 的作用撤回的矩阵。\n\n## 相关链接\n\n[[矩阵乘法|乘法]]、[[消元]]、[[不存在的笔记]]。\n\n"
               "## 出处\n\n- [[strang-ila.pdf#page=108|Strang §2.5 p.88]]\n- %% 注释 %%\n")
    write_note(vault, "10-概念与定理", "矩阵乘法", {"id": "matrix-mult"}, "## 一句话直觉\n\n行乘列。\n")
    write_note(vault, "20-方法与习题", "高斯消元法", {"id": "gauss", "kind": "method", "aliases": ["消元"], "uses": ["inverse-matrix"]},
               "## 适用场景\n\n解方程组。\n")
    return vault


def edit_draft(path, new):
    text = store.read_text(path)
    start = text.index("## 理解（草稿）")
    end = text.index("## 想一想")
    store.atomic_write_text(path, text[:start] + f"## 理解（草稿）\n\n{new}\n\n" + text[end:])


def place_ok(study, id, **overrides):
    args = dict(title="撤销操作", domain="理学/数学", links=[{"id": "inverse-matrix", "why": "都在讲把一步操作撤回"}],
                draft="逆矩阵就是撤销键。", question="哪些操作撤不回？")
    args.update(overrides)
    return nodes.place_fragment(study, id, **args)


def test_capture_saves_seed_and_increments_id(vault):
    first = nodes.capture_fragment(vault, "  袜子和鞋：先穿的后脱。\n", "desk")
    second = nodes.capture_fragment(vault, "第二条", "chat")
    assert first == {"id": "f-20261021-1", "path": "05-碎片/f-20261021-1.md", "status": "seed"}
    assert second["id"] == "f-20261021-2"
    text = store.read_text(vault.root / first["path"])
    assert "source: desk" in text and "## 原文\n\n袜子和鞋：先穿的后脱。\n" in text
    listed = nodes.fragment_list(vault)
    assert listed["pending"] == 2 and [row["id"] for row in listed["fragments"]] == ["f-20261021-2", "f-20261021-1"]
    assert listed["fragments"][1]["title"] == "袜子和鞋：先穿的后脱。" and listed["fragments"][1]["status"] == "seed"


@pytest.mark.parametrize("text,source", [("", "chat"), ("   ", "desk"), (None, "chat"), ("x" * 20001, "chat"), ("ok", "mail")])
def test_capture_rejects_bad_input(vault, text, source):
    with pytest.raises(ToolError):
        nodes.capture_fragment(vault, text, source)
    assert not (vault.root / "05-碎片").exists() or not list((vault.root / "05-碎片").glob("*.md"))


def test_raw_with_headings_and_fences_is_kept_verbatim(vault):
    raw = "## 不是标题\n```python\nprint(1)\n```\n~~~\n未闭合"
    result = nodes.capture_fragment(vault, raw)
    place_ok(vault, result["id"], links=[])
    node = nodes.graph(vault).by_id[result["id"]]
    assert nodes.raw_text(node.sections) == raw
    assert [name for name, _ in node.sections] == ["原文", "理解（草稿）", "想一想", "相关"]


def test_place_writes_sections_renames_once_and_keeps_raw(graph_vault):
    seed = nodes.capture_fragment(graph_vault, "袜子和鞋：先穿的后脱。")
    result = place_ok(graph_vault, seed["id"])
    assert result == {"id": seed["id"], "path": "05-碎片/撤销操作.md", "status": "placed", "warnings": []}
    assert not (graph_vault.root / seed["path"]).exists()
    text = store.read_text(graph_vault.root / result["path"])
    assert "domain: 理学/数学" in text and "placed: '2026-10-21T10:00:00+08:00'" in text
    assert "- [[逆矩阵]]：都在讲把一步操作撤回\n" in text and "哪些操作撤不回？" in text
    again = place_ok(graph_vault, seed["id"], title="新标题", domain="交叉学科", links=[])
    assert again["path"] == result["path"] and again["status"] == "placed"
    node = nodes.graph(graph_vault).by_id[seed["id"]]
    assert node.title == "新标题" and node.fields["domain"] == "交叉学科" and nodes.raw_text(node.sections) == "袜子和鞋：先穿的后脱。"
    assert "（暂无）" in nodes._text(node.sections, "相关")


def test_title_clash_with_existing_file_gets_id_suffix(graph_vault):
    seed = nodes.capture_fragment(graph_vault, "另一条")
    result = place_ok(graph_vault, seed["id"], title="逆矩阵", links=[])
    assert result["path"] == f"05-碎片/逆矩阵 ({seed['id']}).md"
    assert any("同名节点" in warning for warning in result["warnings"])


def test_learner_edited_draft_becomes_sprout_and_is_not_overwritten(graph_vault):
    seed = nodes.capture_fragment(graph_vault, "原文")
    path = graph_vault.root / place_ok(graph_vault, seed["id"])["path"]
    edit_draft(path, "我自己的话：撤销要倒着来。")
    assert nodes.status(nodes.graph(graph_vault).by_id[seed["id"]]) == "sprout"
    result = place_ok(graph_vault, seed["id"], draft="AI 的新草稿", question="新问题？")
    assert result["status"] == "sprout" and result["warnings"]
    text = store.read_text(path)
    assert "我自己的话：撤销要倒着来。" in text and "AI 的新草稿" not in text and "新问题？" in text


@pytest.mark.parametrize("overrides,message", [
    ({"links": [{"id": "no-such", "why": "x"}]}, "未知节点"),
    ({"links": [{"id": "inverse", "why": "x"}]}, "逆矩阵（inverse-matrix）"),
    ({"links": [{"id": "inverse-matrix", "why": " "}]}, "why"),
    ({"links": [{"id": "inverse-matrix", "why": "a"}, {"id": "inverse-matrix", "why": "b"}]}, "重复"),
    ({"links": [{"id": "matrix-mult", "why": "a"}] * 6}, "最多"),
    ({"links": ["inverse-matrix"]}, "{id, why}"),
    ({"domain": "数学"}, "门类"),
    ({"domain": "理学/数学/代数"}, "门类"),
    ({"title": " "}, "title"),
    ({"draft": ""}, "draft"),
    ({"question": None}, "question"),
    ({"draft": "第一句\n## 偷偷加的标题"}, "##"),
])
def test_place_validation_writes_nothing(graph_vault, overrides, message):
    seed = nodes.capture_fragment(graph_vault, "原文")
    before = store.read_text(graph_vault.root / seed["path"])
    with pytest.raises(ToolError, match=None) as error:
        place_ok(graph_vault, seed["id"], **overrides)
    assert message in str(error.value)
    assert store.read_text(graph_vault.root / seed["path"]) == before


def test_place_rejects_self_link_and_non_fragments(graph_vault):
    seed = nodes.capture_fragment(graph_vault, "原文")
    with pytest.raises(ToolError, match="自己"):
        place_ok(graph_vault, seed["id"], links=[{"id": seed["id"], "why": "x"}])
    with pytest.raises(ToolError, match="找不到碎片"):
        place_ok(graph_vault, "inverse-matrix")


def test_graph_edges_from_wikilinks_aliases_ids_and_fragments(graph_vault):
    seed = nodes.capture_fragment(graph_vault, "原文")
    place_ok(graph_vault, seed["id"])
    detail = nodes.node_detail(graph_vault, "inverse-matrix")
    assert detail["links_out"] == [
        {"id": "matrix-mult", "title": "矩阵乘法", "kind": "concept"},
        {"id": "gauss", "title": "高斯消元法", "kind": "method"},
        {"title": "不存在的笔记", "missing": True},
    ]
    assert detail["links_in"] == [
        {"id": seed["id"], "title": "撤销操作", "kind": "fragment", "why": "都在讲把一步操作撤回"},
        {"id": "gauss", "title": "高斯消元法", "kind": "method"},
    ]
    assert detail["status"] is None and detail["fragment"] is None
    md = detail["md"]
    assert md.startswith("## 一句话直觉") and "# 逆矩阵" not in md
    assert "[乘法](node:matrix-mult)" in md and "[消元](node:gauss)" in md and "不存在的笔记" in md and "[[" not in md
    assert "Strang §2.5 p.88" in md and "注释" not in md
    fragment = nodes.node_detail(graph_vault, seed["id"])
    assert fragment["links_out"] == [{"id": "inverse-matrix", "title": "逆矩阵", "kind": "concept", "why": "都在讲把一步操作撤回"}]
    assert fragment["fragment"] == {"raw": "原文", "draft": "逆矩阵就是撤销键。", "question": "哪些操作撤不回？"}
    assert fragment["md"] == "" and fragment["domain"] == "理学/数学" and fragment["status"] == "placed"
    with pytest.raises(KeyError):
        nodes.node_detail(graph_vault, "nope")


def test_list_nodes_query_status_and_summary(graph_vault):
    seed = nodes.capture_fragment(graph_vault, "关于撤销的一段话")
    other = nodes.capture_fragment(graph_vault, "还没归位")
    place_ok(graph_vault, seed["id"])
    everything = nodes.list_nodes(graph_vault)
    assert len(everything["nodes"]) == 5 and "理学" in everything["domains"]
    by_id = {item["id"]: item for item in everything["nodes"]}
    assert by_id["inverse-matrix"]["summary"] == "能把 $A$ 的作用撤回的矩阵。" and "status" not in by_id["inverse-matrix"]
    assert by_id[seed["id"]]["summary"] == "逆矩阵就是撤销键。" and by_id[other["id"]]["status"] == "seed"
    assert [item["id"] for item in nodes.list_nodes(graph_vault, status_filter="seed")["nodes"]] == [other["id"]]
    assert [item["id"] for item in nodes.list_nodes(graph_vault, query="a^{-1}")["nodes"]] == ["inverse-matrix"]
    assert [item["id"] for item in nodes.list_nodes(graph_vault, query="行 乘列")["nodes"]] == ["matrix-mult"]
    with pytest.raises(ToolError):
        nodes.list_nodes(graph_vault, status_filter="done")


def test_mcp_wrappers_use_vault_and_attach_url(graph_vault, monkeypatch):
    monkeypatch.setattr(viewer_http, "node_url", lambda study, id: f"http://desk/#/node/{id}")
    result = nodes.capture("记一下")
    assert result["url"] == f"http://desk/#/node/{result['id']}"
    placed = nodes.place(result["id"], "标题", "哲学", [], "草稿", "问题？")
    assert placed["url"] == result["url"] and placed["status"] == "placed"
    assert nodes.nodes(status="placed")["nodes"][0]["id"] == result["id"]

    def broken(study, id):
        raise RuntimeError("desk down")
    monkeypatch.setattr(viewer_http, "node_url", broken)
    assert nodes.capture("书桌没开也能存")["url"] is None


def test_desk_http_capture_list_and_node(graph_vault):
    with TestClient(viewer_http.create_app(graph_vault)) as client:
        assert client.get("/api/fragments").json() == {"fragments": [], "pending": 0}
        response = client.post("/api/capture", json={"text": "高斯消元法和逆矩阵的关系"})
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "seed" and body["id"] == "f-20261021-1"
        assert body["hints"] == [{"id": "gauss", "title": "高斯消元法"}, {"id": "inverse-matrix", "title": "逆矩阵"}]
        listed = client.get("/api/fragments?limit=5").json()
        assert listed["pending"] == 1 and listed["fragments"][0]["preview"] == "高斯消元法和逆矩阵的关系"
        assert client.post("/api/capture", json={"text": "  "}).status_code == 400
        assert client.post("/api/capture", content=b"not json").status_code == 400
        assert client.get("/api/fragments?limit=x").status_code == 400
        node = client.get(f"/api/node/{body['id']}").json()
        assert node["fragment"]["raw"] == "高斯消元法和逆矩阵的关系" and node["status"] == "seed"
        assert client.get("/api/node/inverse-matrix").json()["title"] == "逆矩阵"
        missing = client.get("/api/node/nope")
        assert missing.status_code == 404 and "error" in missing.json()


def run_hook(event, cwd):
    body = {"cwd": str(cwd), "session_id": "s"}
    result = subprocess.run([sys.executable, "-m", "study_harness.hooks_cli", event], input=json.dumps(body).encode(),
                            capture_output=True, timeout=15, env={"PYTHONUTF8": "1", "STUDY_NOW": "2026-10-21T10:00:00+08:00",
                                                                  "PATH": "", "SYSTEMROOT": ""})
    assert result.returncode == 0 and result.stderr == b""
    return json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"] if result.stdout.strip() else None


def test_hooks_announce_pending_fragments_until_placed(graph_vault):
    assert run_hook("prompt-submit", graph_vault.root) is None
    seed = nodes.capture_fragment(graph_vault, "## 原文里的标题\n第二行很长" + "字" * 100)
    text = run_hook("prompt-submit", graph_vault.root)
    assert "1 条待归位碎片" in text and "nodes 和 place" in text
    preview = json.loads(text.splitlines()[1])
    assert preview["id"] == seed["id"] and preview["preview"].startswith("## 原文里的标题 第二行") and len(preview["preview"]) == 80
    assert "待归位碎片：1" in run_hook("session-start", graph_vault.root)
    place_ok(graph_vault, seed["id"])
    assert run_hook("prompt-submit", graph_vault.root) is None
    assert "待归位碎片：0" in run_hook("session-start", graph_vault.root)


def test_hook_seed_scan_stays_light(graph_vault):
    nodes.capture_fragment(graph_vault, "x")
    code = ("import sys; from study_harness.hooks_cli import handle; r = handle('prompt-submit', {'cwd': " + repr(str(graph_vault.root))
            + "}); assert '待归位' in r['hookSpecificOutput']['additionalContext']; "
            "assert not any(m in sys.modules for m in ('mcp', 'study_harness.nodes', 'study_harness.notes', 'study_harness.context'))")
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, timeout=15)
    assert result.returncode == 0, result.stderr.decode()


def test_broken_fragment_file_does_not_break_listing(graph_vault):
    nodes.capture_fragment(graph_vault, "好的")
    store.atomic_write_text(graph_vault.root / "05-碎片" / "坏的.md", "---\nid: [unclosed\nkind: fragment\n---\n")
    assert len(nodes.fragment_list(graph_vault)["fragments"]) == 1
    assert len(hooks_cli._seeds(hooks_cli._study(graph_vault.root))) == 1
    assert notes  # notes module untouched by fragments


def test_subject_note_from_fragment(graph_vault):
    seed = nodes.capture_fragment(graph_vault, "矩阵能撤销吗？")["id"]
    place_ok(graph_vault, seed)
    result = notes.note_upsert("connection", "undo-proof", "何时能撤销", fields={"source_fragment": seed},
                               sections={"证明与推导": "若 B 是逆，则 B(Ax)=x。", "用途": "还原输入。", "AI 审阅": "过时的指令"})
    assert result["path"] == "知识笔记/理学/数学/何时能撤销.md"
    got = notes.note_get("undo-proof")
    assert "AI 审阅" not in got["sections"] and "[[撤销操作]]" in got["sections"]["来源碎片"]
    assert notes.note_upsert("connection", "undo-proof", "何时能撤销", fields={"source_fragment": seed})["path"] == result["path"]
    graph = nodes.network(graph_vault)
    assert any(e["source"] == "undo-proof" and e["target"] == seed for e in graph["edges"])
    with pytest.raises(ToolError):
        notes.note_upsert("concept", "bad", "越界", fields={"domain": "../其他"})


def test_graph_course_order_and_prerequisite_metadata(graph_vault):
    course = graph_vault.course("demo")
    store.write_yaml(course.outline_yaml, {"units": [{"id": "a", "title": "准备"},
                     {"id": "b", "title": "矩阵运算", "pages": {"sid": "demo-book", "printed": [78, 80]}}]})
    write_note(graph_vault, "10-概念与定理", "例子", {"id": "example", "courses": ["demo"],
               "cites": ["[[demo-book.pdf#page=98|Demo p.78]]"], "prereqs": ["消元"]}, "")
    data = nodes.network(graph_vault)
    example = next(n for n in data["nodes"] if n["id"] == "example")
    assert data["courses"] == {"demo": "演示课程"}
    assert example["unitOrder"] == 1 and example["requires"] == ["gauss"]
