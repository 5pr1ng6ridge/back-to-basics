from __future__ import annotations

import asyncio
import json
import os

import pytest

from study_harness import context, notes, server, store, viewer_http


def _call(mcp, name, **arguments):
    result = asyncio.run(mcp.call_tool(name, arguments))
    assert not result.is_error
    content, = result.content
    assert content.type == "text"
    return json.loads(content.text)


@pytest.fixture
def mcp(monkeypatch):
    monkeypatch.setattr(viewer_http, "ensure_viewer", lambda course: None)
    return server.build()


@pytest.fixture
def planned(mcp, course):
    result = _call(mcp, "outline_save", yaml_text=store.dumps_yaml({
        "v": 1, "course": course.id,
        "units": [{"id": "u1", "title": "向量"}, {"id": "u2", "title": "消元", "prereqs": ["u1"]}],
    }))
    assert result == {"ok": True, "errors": [], "units": 2}
    return course


def test_progress_refreshes_both_pages_and_skips_unchanged_writes(mcp, planned):
    root = planned.study.root
    moc = root / "40-课程" / "演示课程" / "MOC.md"
    home = root / "00-home.md"
    assert "u2 消元 🔒" in store.read_text(moc)
    assert "进度：0/2" in store.read_text(home)

    result = _call(mcp, "progress_update", unit="u1", state="done")
    assert result["unlocked"] == ["u2"]
    assert "[x] u1 向量" in store.read_text(moc)
    assert "进度：1/2" in store.read_text(home)
    assert "下一步：u2 消元" in store.read_text(home)

    pages = (moc, home)
    for path in pages:
        os.utime(path, (1_700_000_000, 1_700_000_000))
    snapshots = [(path.read_bytes(), path.stat().st_mtime_ns) for path in pages]
    _call(mcp, "progress_update", unit="u1", state="done")
    assert [(path.read_bytes(), path.stat().st_mtime_ns) for path in pages] == snapshots


def test_note_refreshes_current_associated_and_referencing_courses(mcp, course):
    study = course.study
    titles = {"other": "另一门课", "referencing": "引用课程", "unrelated": "无关课程"}
    for cid, title in titles.items():
        other = context.Course(study, cid)
        store.write_yaml(other.course_yaml, {**course.meta(), "id": cid, "title": title})
    referring = study.course("referencing")
    store.write_yaml(referring.outline_yaml, {"v": 1, "course": referring.id, "units": [
        {"id": "u1", "title": "向量", "concepts": ["vector"]},
    ]})
    study.set_active(course.id)
    maps = study.root / "40-课程"
    other_moc = maps / titles["other"] / "MOC.md"

    result = _call(mcp, "note_upsert", kind="concept", id="vector", title="向量", fields={"courses": ["other"]})
    assert result["warnings"] == []
    assert "- [[向量]]" in store.read_text(other_moc)
    assert "- [[向量]]" in store.read_text(maps / "演示课程" / "MOC.md")
    assert "  - [[向量]]" in store.read_text(maps / titles["referencing"] / "MOC.md")
    assert not (maps / titles["unrelated"] / "MOC.md").exists()

    _call(mcp, "note_upsert", kind="concept", id="vector", title="向量", fields={"courses": []})
    assert "[[向量]]" not in store.read_text(other_moc)


def test_review_refreshes_home(mcp, vault):
    _call(mcp, "note_upsert", kind="concept", id="vector", title="向量")
    card = _call(mcp, "srs_add", note="vector")["added"][0]
    home = vault.root / "00-home.md"
    assert "待复习：1 张卡片" in store.read_text(home)
    assert "- [[向量]]" in store.read_text(home)

    _call(mcp, "srs_review", card=card, rating="easy")
    assert "待复习：0 张卡片" in store.read_text(home)
    assert "- [[向量]]" not in store.read_text(home)


def test_failed_map_refresh_appends_warning_and_still_updates_home(mcp, vault, monkeypatch, caplog):
    def broken_moc(course):
        raise OSError("test MOC failure")

    monkeypatch.setattr(notes, "moc_regen", broken_moc)
    result = _call(mcp, "note_upsert", kind="concept", id="vector", title="向量", sections={"我的理解": "代写"})
    assert result["created"] is True
    assert set(result) == {"path", "sha", "created", "warnings"}
    assert result["warnings"] == [
        "已忽略受保护段落「我的理解」；请由学习者在 Obsidian 中填写。",
        "课程地图/首页没能自动更新：test MOC failure",
    ]
    assert (vault.root / result["path"]).is_file()
    assert "当前主线" in store.read_text(vault.root / "00-home.md")
    assert "test MOC failure" in caplog.text


def test_rejected_outline_does_not_refresh_pages(mcp, vault):
    result = _call(mcp, "outline_save", yaml_text="[")
    assert result["ok"] is False
    assert not (vault.root / "00-home.md").exists()
    assert not (vault.root / "40-课程" / "演示课程" / "MOC.md").exists()


@pytest.mark.parametrize("first_call", ["course_get", "course_open", "course_list"])
def test_first_course_call_refreshes_due_cards_once(mcp, vault, monkeypatch, first_call):
    _call(mcp, "note_upsert", kind="concept", id="vector", title="向量")
    card = _call(mcp, "srs_add", note="vector")["added"][0]
    due = _call(mcp, "srs_review", card=card, rating="easy")["due"]
    home = vault.root / "00-home.md"
    assert "待复习：0 张卡片" in store.read_text(home)

    monkeypatch.setenv("STUDY_NOW", due)
    _call(mcp, first_call)
    assert "待复习：1 张卡片" in store.read_text(home)

    def unexpected_refresh(study):
        pytest.fail("home was refreshed again in the same vault")

    monkeypatch.setattr(notes, "home_update", unexpected_refresh)
    for name in ("course_get", "course_open", "course_list"):
        _call(mcp, name)


def test_opening_another_vault_refreshes_its_home(mcp, vault, tmp_path):
    _call(mcp, "course_list")
    other = tmp_path / "other"
    (other / ".study").mkdir(parents=True)
    store.write_yaml(other / ".study" / "vault.yaml", vault.vault_config())
    store.write_yaml(other / ".study" / "other" / "course.yaml", {
        **vault.course("demo").meta(), "id": "other", "title": "另一门课", "materials": [],
    })
    _call(mcp, "course_open", root=str(other), course="other")
    assert "另一门课" in store.read_text(other / "00-home.md")


def test_lesson_save_refreshes_active_unit_in_map_and_bookmark_at_home(mcp, planned):
    result = _call(mcp, "lesson_save", unit="u1", markdown="## 向量\n\n向量是什么？\n")
    assert result["ok"]
    root = planned.study.root
    assert "u1 向量 ▶" in store.read_text(root / "40-课程" / "演示课程" / "MOC.md")
    assert "上次停在：u1" in store.read_text(root / "00-home.md")


def test_upgrade_refreshes_viewer_links(mcp, planned):
    study = planned.study
    port = study.viewer_port() + 1
    store.write_yaml(planned.course_yaml, {**planned.meta(), "viewer": {"port": port}})
    assert _call(mcp, "vault_upgrade")["port"] == port
    assert f"127.0.0.1:{port}/c/demo/" in store.read_text(study.root / "40-课程" / "演示课程" / "MOC.md")
    assert f"127.0.0.1:{port}/c/demo/" in store.read_text(study.root / "00-home.md")


def test_manual_page_tools_are_absent(mcp):
    tools = {tool.name for tool in asyncio.run(mcp.list_tools())}
    assert {"moc_regen", "home_update"}.isdisjoint(tools)
