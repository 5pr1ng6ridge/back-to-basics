from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fsrs import Card
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from study_harness import notes, schemas, srs, store


def _note(vault, id="linear", title="线性组合"):
    return notes.note_upsert("concept", id, title)


def test_frozen_clock_add_review_and_due_again(vault, monkeypatch):
    _note(vault)
    result = srs.srs_add("linear")
    assert result["added"] == ["linear:explain"]
    state = store.read_json(vault.srs_json)
    assert schemas.validate_state("srs", state) == []
    first = Card.from_dict(state["cards"]["linear:explain"]["fsrs"])
    assert first.due == datetime(2026, 10, 21, 2, 0, tzinfo=timezone.utc)
    assert srs.due_count(vault) == 1
    got = srs.srs_due()["cards"][0]
    assert got["title"] == "线性组合"
    assert got["path"] == "10-概念与定理/线性组合.md"
    assert got["kind"] == "concept"
    assert got["question"] == "用自己的话解释"
    review = srs.srs_review("linear:explain", "good")
    assert datetime.fromisoformat(review["due"]) > first.due
    assert srs.due_count(vault) == 0
    assert srs.srs_due()["cards"] == []
    log = store.read_jsonl(vault.srs_log)
    assert len(log) == 1 and log[0]["rating"] == 3
    assert log[0]["review"]["review_datetime"] == "2026-10-21T02:00:00+00:00"
    reviewed_state = store.read_json(vault.srs_json)
    assert srs.srs_add("linear")["added"] == []
    assert store.read_json(vault.srs_json) == reviewed_state
    monkeypatch.setenv("STUDY_NOW", (datetime.fromisoformat(review["due"]) + timedelta(seconds=1)).isoformat())
    assert srs.due_count(vault) == 1


def test_types_sorted_limit_and_global_courses(vault):
    _note(vault)
    _note(vault, "other", "另一概念")
    srs.srs_add("linear", ["recall", "explain", "apply", "explain"])
    srs.srs_add("other")
    cards = srs.due(vault)
    assert len(cards) == 4
    assert [card["card"] for card in cards] == sorted(card["card"] for card in cards)
    assert {card["question"] for card in cards} == {"用自己的话解释", "做一道小题", "复述定义/定理"}
    assert len(srs.due(vault, 2)) == 2
    assert srs.due(vault, 0) == []
    state = store.read_json(vault.srs_json)
    assert len({card["fsrs"]["card_id"] for card in state["cards"].values()}) == 4
    store.write_yaml(vault.study_dir / "second" / "course.yaml", {"id": "second", "title": "第二门课", "materials": []})
    vault.set_active("second")
    assert len(srs.srs_due()["cards"]) == 4
    assert srs.srs_add("linear")["added"] == []
    notes.home_update(vault)
    text = store.read_text(vault.root / "00-home.md")
    assert "待复习：4 张卡片" in text and "[[线性组合]]" in text


@pytest.mark.parametrize("rating", [1, 2, 3, 4, "again", "hard", "good", "easy", "GOOD"])
def test_rating_options(vault, rating):
    _note(vault)
    srs.srs_add("linear")
    assert srs.srs_review("linear:explain", rating)["rating"] in range(1, 5)


@pytest.mark.parametrize("rating", [0, 5, "bad", True, 2.5, None])
def test_bad_rating(vault, rating):
    _note(vault)
    srs.srs_add("linear")
    before = store.read_text(vault.srs_json)
    with pytest.raises(ToolError, match="rating"):
        srs.srs_review("linear:explain", rating)
    assert store.read_text(vault.srs_json) == before


def test_missing_note_card_and_invalid_types(vault):
    with pytest.raises(ToolError, match="笔记"):
        srs.srs_add("missing")
    _note(vault)
    with pytest.raises(ToolError, match="types"):
        srs.srs_add("linear", ["bad"])
    with pytest.raises(ToolError, match="复习卡"):
        srs.srs_review("missing:explain", 3)
    with pytest.raises(ToolError, match="limit"):
        srs.due(vault, -1)


def test_time_backwards(vault, monkeypatch):
    _note(vault)
    srs.srs_add("linear")
    srs.srs_review("linear:explain", 3)
    monkeypatch.setenv("STUDY_NOW", "2026-10-20T02:00:00+00:00")
    with pytest.raises(ToolError, match="时钟"):
        srs.srs_review("linear:explain", 3)


def test_register():
    srs.register(MCPServer("test-srs"))
