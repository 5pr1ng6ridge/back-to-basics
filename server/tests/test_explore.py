from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from study_harness import context, course as courses, explore, schemas, store, viewer_http


def test_register():
    from mcp.server.mcpserver import MCPServer
    explore.register(MCPServer("test-explore"))


def test_topic_creates_valid_outline_progress_and_switches_course(vault, monkeypatch):
    monkeypatch.setattr(viewer_http, "viewer_url", lambda course, unit: f"http://viewer/c/{course.id}/#/lesson/{unit}")
    result = explore.topic_create("为何可以换基？", "线性变换为何不随基改变？", concepts=["basis"],
                                  related=[{"course": "demo", "unit": "u1"}])
    assert result == {"unit": "t-20261021-1", "course": "explore", "url": "http://viewer/c/explore/#/lesson/t-20261021-1"}
    selected = vault.course("explore")
    assert context.get_course().id == "explore"
    assert store.read_json(vault.state_json)["last"] == "explore"
    outline = selected.outline()
    assert not schemas.validate_state("outline", outline)
    assert outline["units"] == [{"id": result["unit"], "title": "为何可以换基？", "chapter": "自由探索",
                                 "question": "线性变换为何不随基改变？", "concepts": ["basis"],
                                 "related": [{"course": "demo", "unit": "u1"}]}]
    progress = selected.progress()
    assert not schemas.validate_state("progress", progress)
    assert progress["units"][result["unit"]] == {"state": "active", "started": "2026-10-21T10:00:00+08:00"}
    assert progress["bookmark"] == {"unit": result["unit"], "step": "explore", "at": "2026-10-21T10:00:00+08:00"}
    assert not selected.meta()["materials"]


def test_topics_append_keep_prior_progress_and_handle_unavailable_viewer(vault, monkeypatch):
    def unavailable(*args):
        raise RuntimeError("viewer unavailable")
    monkeypatch.setattr(viewer_http, "viewer_url", unavailable)
    first = explore.topic_create("主题一", "问题一")
    selected = vault.course("explore")
    courses.update_progress(selected, first["unit"], state="done")
    old = selected.progress()["units"][first["unit"]].copy()
    second = explore.topic_create("主题二", "问题二")
    assert second["unit"] == "t-20261021-2" and second["url"] is None
    assert len(selected.outline()["units"]) == 2
    assert selected.progress()["units"][first["unit"]] == old
    monkeypatch.setenv("STUDY_NOW", "2026-10-22T10:00:00+08:00")
    assert explore.topic_create("主题三", "问题三")["unit"] == "t-20261022-1"


@pytest.mark.parametrize("kwargs", [
    {"title": "", "question": "问题"}, {"title": "主题", "question": " "},
    {"title": "主题", "question": "问题", "concepts": "bad"},
    {"title": "主题", "question": "问题", "related": [{"course": "demo"}]},
])
def test_invalid_topic_does_not_modify_outline_or_progress(vault, kwargs, monkeypatch):
    monkeypatch.setattr(viewer_http, "viewer_url", lambda *args: None)
    explore.topic_create("已有", "原问题")
    selected = vault.course("explore")
    old_outline, old_progress = selected.outline_yaml.read_bytes(), selected.progress_json.read_bytes()
    with pytest.raises(ToolError):
        explore.topic_create(**kwargs)
    assert selected.outline_yaml.read_bytes() == old_outline
    assert selected.progress_json.read_bytes() == old_progress


def test_invalid_existing_progress_prevents_topic_write(vault):
    selected = courses.ensure_explore(vault)
    store.write_json(selected.progress_json, {"v": 1, "units": {"old": {"state": "invalid"}}})
    with pytest.raises(ToolError):
        explore.topic_create("主题", "问题")
    assert not selected.outline_yaml.exists()
    assert context.get_course().id == "demo"


def test_question_queue_global_and_course_associations(course):
    vault = course.study
    assert explore.question_list() == {"questions": []}
    first = explore.question_add("为何要用复数？")
    assert "course" not in first and "unit" not in first
    store.write_yaml(course.outline_yaml, {"v": 1, "course": "demo", "units": [{"id": "u1", "title": "概念"}]})
    second = explore.question_add("这个证明能推广吗？", unit="u1")
    third = explore.question_add("显式课程", course="demo")
    assert second["course"] == "demo" and second["unit"] == "u1"
    assert third["course"] == "demo" and "unit" not in third
    assert len({first["id"], second["id"], third["id"]}) == 3
    assert explore.question_list(limit=2)["questions"] == [third, second]
    assert explore.question_list(limit=0) == {"questions": []}
    assert all(not schemas.validate_state("question", row) for row in store.read_jsonl(vault.questions_jsonl))
    snapshot = vault.questions_jsonl.read_bytes()
    explore.question_list()
    assert vault.questions_jsonl.read_bytes() == snapshot
    assert context.get_course().id == "demo"


def test_question_close_preserves_others_and_validates_before_write(vault):
    first, second = explore.question_add("问题一"), explore.question_add("问题二")
    result = explore.question_close(first["id"], topic="t-20261021-1", note="见主题的讨论")
    assert result == {**first, "status": "done", "closed": "2026-10-21T10:00:00+08:00",
                      "topic": "t-20261021-1", "note": "见主题的讨论"}
    assert explore.question_list()["questions"] == [second]
    assert explore.question_list("done")["questions"] == [result]
    assert not schemas.validate_state("question", result)
    before = vault.questions_jsonl.read_bytes()
    with pytest.raises(ToolError):
        explore.question_close(second["id"], note=42)
    assert vault.questions_jsonl.read_bytes() == before
    dropped = explore.question_close(second["id"], status="dropped")
    assert explore.question_list("dropped")["questions"] == [dropped]
    with pytest.raises(ToolError):
        explore.question_close("missing")
    with pytest.raises(ToolError):
        explore.question_close(first["id"], status="open")


@pytest.mark.parametrize("kwargs", [{"text": ""}, {"text": " "}, {"text": "问题", "course": "missing"}, {"text": "问题", "course": "demo", "unit": "missing"}])
def test_invalid_question_not_appended(vault, kwargs):
    with pytest.raises(ToolError):
        explore.question_add(**kwargs)
    assert not vault.questions_jsonl.exists()


@pytest.mark.parametrize("kwargs", [{"limit": -1}, {"limit": True}, {"status": "unknown"}])
def test_question_list_validation(vault, kwargs):
    with pytest.raises(ToolError):
        explore.question_list(**kwargs)


def test_explore_works_before_any_regular_course(tmp_path, monkeypatch):
    root = tmp_path / "empty-vault"
    (root / ".study").mkdir(parents=True)
    study = context.open_root(root)
    monkeypatch.setattr(viewer_http, "viewer_url", lambda *args: None)
    question = explore.question_add("独立于课程的问题")
    topic = explore.topic_create("探索", question["text"])
    explore.question_close(question["id"], topic=topic["unit"])
    assert study.course_ids() == ["explore"]
    assert context.get_course().id == "explore"
    assert not schemas.validate_state("outline", study.course("explore").outline())
    assert not schemas.validate_state("progress", study.course("explore").progress())


def test_parallel_topics_have_unique_ids_and_keep_progress(vault, monkeypatch):
    monkeypatch.setattr(viewer_http, "viewer_url", lambda *args: None)
    with ThreadPoolExecutor(max_workers=4) as executor:
        topics = list(executor.map(lambda n: explore.topic_create(f"主题 {n}", f"问题 {n}"), range(8)))
    selected = vault.course("explore")
    assert {topic["unit"] for topic in topics} == {f"t-20261021-{n}" for n in range(1, 9)}
    assert {unit["id"] for unit in selected.outline()["units"]} == set(selected.progress()["units"])
    assert len(selected.outline()["units"]) == 8
    assert not schemas.validate_state("outline", selected.outline())
    assert not schemas.validate_state("progress", selected.progress())


def test_parallel_question_append_and_close_keep_every_record(vault):
    with ThreadPoolExecutor(max_workers=4) as executor:
        rows = list(executor.map(explore.question_add, [f"问题 {n}" for n in range(12)]))
    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(lambda row: explore.question_close(row["id"]), rows))
    saved = store.read_jsonl(vault.questions_jsonl)
    assert len(saved) == 12
    assert {row["id"] for row in saved} == {row["id"] for row in rows}
    assert all(row["status"] == "done" for row in saved)
    assert all(not schemas.validate_state("question", row) for row in saved)
