from __future__ import annotations

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from study_harness import attempts, concepts, context, schemas, store
from study_harness.context import Course


def write_note(vault, id, title, **fields):
    path = vault.root / "10-概念与定理" / f"{id}.md"
    front = {"id": id, "title": title, "kind": "concept", **fields}
    store.atomic_write_text(path, "---\n" + store.dumps_yaml(front) + "---\n\n## 我的理解\n\n学习者原文\n")
    return path


def write_outline(course, units):
    outline = {"v": 1, "course": course.id, "units": units}
    assert not schemas.validate_state("outline", outline)
    store.write_yaml(course.outline_yaml, outline)


def test_register():
    from mcp.server.mcpserver import MCPServer
    concepts.register(MCPServer("test-concepts"))


def test_missing_data_explicit_without_current_course(vault, monkeypatch):
    monkeypatch.setattr(type(vault), "active_id", lambda self: None)
    result = concepts.concept_status(["unknown"])["concepts"]
    assert result == [{"id": "unknown", "note": None, "srs": [], "units": [], "materials": [], "used_by": [],
                       "evidence": {"attempts": 0, "correct": 0, "partial": 0, "incorrect": 0, "pending": 0, "last_at": None}}]
    assert not vault.srs_json.exists()
    assert not (vault.study_dir / 'questions.jsonl').exists()


def test_all_sources_cross_course_evidence_and_read_only(course, monkeypatch):
    vault = course.study
    path = write_note(vault, "vector", "向量", aliases=["Vector", "线性量"], status="understood",
                      understanding="reviewed", understand=4, compute=2)
    before_note = path.read_bytes()
    write_outline(course, [
        {"id": "u1", "title": "向量", "concepts": ["vector", "dot-product"]},
        {"id": "u2", "title": "复习", "concepts": ["vector"], "mode": "check"},
        {"id": "u3", "title": "只要求", "requires_concepts": ["vector"]},
    ])
    store.write_json(course.progress_json, {"v": 1, "bookmark": None, "units": {"u1": {"state": "done"}, "u2": {"state": "active"}}})
    other = Course(vault, "other")
    store.write_yaml(other.course_yaml, {**course.meta(), "id": "other", "materials": []})
    write_outline(other, [{"id": "u1", "title": "另一视角", "concepts": ["vector"], "mode": "bridge"}])
    store.write_json(other.progress_json, {"v": 1, "units": {"u1": {"state": "active"}}})
    store.write_yaml(vault.map_yaml("demo-book"), {"v": 1, "sid": "demo-book", "sections": [
        {"id": "1", "title": "教授向量", "printed": [1, 10], "kind": "core", "concepts": ["vector", "map-only"]},
        {"id": "2", "title": "使用向量", "pdf": [40, 45], "kind": "application", "concepts": [], "uses": ["vector", "used-only"]},
    ]})
    store.write_json(vault.srs_json, {"v": 1, "cards": {
        "vector:explain": {"note": "vector", "type": "explain", "fsrs": {
            "due": "2026-10-25T00:00:00+00:00", "stability": 8.5, "difficulty": 4.2,
            "reps": 7, "lapses": 2, "last_review": "2026-10-20T10:00:00+08:00"}},
        "vector:apply": {"note": "vector", "type": "apply", "fsrs": {"due": "2026-10-21T00:00:00+00:00"}},
        "dot-product:recall": {"note": "dot-product", "type": "recall", "fsrs": {}},
    }})
    attempts.record(course, unit="u1", item="q1", kind="text", answer="first", verdict="incorrect", checker="agent", via="viewer")
    attempts.record(course, unit="u1", item="q1", kind="text", answer="reviewed", verdict="correct", checker="agent", via="chat")
    attempts.record(course, unit="u1", item="q2", kind="text", answer="part", verdict="partial", checker="agent", via="chat")
    attempts.record(course, unit="u2", item="q1", kind="text", answer="later", verdict="pending", checker="none", via="viewer")
    attempts.record(course, unit="u3", item="q1", kind="text", answer="ignore", verdict="correct", checker="agent", via="chat")
    monkeypatch.setenv("STUDY_NOW", "2026-10-21T04:00:00+00:00")
    attempts.record(other, unit="u1", item="q1", kind="text", answer="other", verdict="incorrect", checker="agent", via="viewer")
    before = {file: file.read_bytes() for file in (course.attempts_jsonl, other.attempts_jsonl, course.progress_json, vault.srs_json)}
    context.get_study().set_active("other")
    result = concepts.concept_status(["vector"])["concepts"][0]
    assert result["note"] == {"title": "向量", "kind": "concept", "status": "understood", "understanding": "reviewed",
                              "understand": 4, "compute": 2, "prove": None, "path": path.resolve().as_posix()}
    assert result["units"] == [
        {"course": "demo", "unit": "u1", "title": "向量", "state": "done", "mode": "learn"},
        {"course": "demo", "unit": "u2", "title": "复习", "state": "active", "mode": "check"},
        {"course": "other", "unit": "u1", "title": "另一视角", "state": "active", "mode": "bridge"},
    ]
    assert result["materials"] == [{"sid": "demo-book", "section": "1", "title": "教授向量", "printed": [1, 10], "kind": "core"}]
    assert result["used_by"] == [{"sid": "demo-book", "section": "2"}]
    assert result["evidence"] == {"attempts": 4, "correct": 1, "partial": 1, "pending": 1, "incorrect": 1,
                                   "last_at": "2026-10-21T04:00:00+00:00"}
    cards = {row["type"]: row for row in result["srs"]}
    assert cards["explain"]["reps"] == 7 and cards["explain"]["lapses"] == 2
    assert cards["explain"]["stability"] == 8.5 and cards["explain"]["difficulty"] == 4.2
    assert cards["apply"]["reps"] is None and cards["apply"]["last_review"] is None
    assert path.read_bytes() == before_note
    assert all(file.read_bytes() == data for file, data in before.items())
    assert context.get_course().id == "other"


def test_selection_aliases_limits_and_required_concepts(course):
    vault = course.study
    write_note(vault, "alpha", "特征值", aliases="Eigenvalue")
    write_note(vault, "beta", "其他概念")
    write_outline(course, [{"id": "u1", "title": "延伸", "concepts": ["outline-only"], "requires_concepts": ["prereq-only"]}])
    store.write_yaml(vault.map_yaml("demo-book"), {"v": 1, "sid": "demo-book", "sections": [
        {"id": "A", "title": "应用", "pdf": [1, 2], "kind": "application", "concepts": ["map-only"], "uses": ["used-only"]}]})
    assert [row["id"] for row in concepts.concept_status()["concepts"]] == ["alpha", "beta", "map-only", "outline-only", "prereq-only", "used-only"]
    assert concepts.concept_status(query="EIGEN")["concepts"][0]["id"] == "alpha"
    assert concepts.concept_status(query="特征")["concepts"][0]["id"] == "alpha"
    assert concepts.concept_status(query="no-match") == {"concepts": []}
    assert [row["id"] for row in concepts.concept_status(["beta", "alpha", "beta"], limit=1)["concepts"]] == ["beta"]
    assert concepts.concept_status([], query="特征") == {"concepts": []}
    assert concepts.concept_status(limit=0) == {"concepts": []}
    assert concepts.concept_status(["prereq-only"])["concepts"][0]["units"] == []


@pytest.mark.parametrize("kwargs", [{"limit": -1}, {"limit": True}, {"concepts": "alpha"}, {"concepts": [""]}, {"query": 42}])
def test_invalid_query_inputs(vault, kwargs):
    with pytest.raises(ToolError):
        concepts.concept_status(**kwargs)
