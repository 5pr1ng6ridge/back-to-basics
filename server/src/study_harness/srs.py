"""Vault-global FSRS scheduling for shared notes."""

from __future__ import annotations

from datetime import timezone

from fsrs import Card, Rating, Scheduler
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import context, notes, paths, schemas, store
from .context import Study

# explain 卡复习时出一道新的综合题（学习者不喜欢背诵式的复述）。
_STYLES = {"explain": "综合题", "apply": "做一道小题", "recall": "复述定义/定理"}
_RATINGS = {"again": Rating.Again, "hard": Rating.Hard, "good": Rating.Good, "easy": Rating.Easy}


def _clock():
    return paths.now().astimezone(timezone.utc)


def _state(study: Study) -> dict:
    state = store.read_json(study.srs_json, {"v": 1, "cards": {}})
    if schemas.validate_state("srs", state):
        raise ToolError("复习状态格式无效；请检查 .study/srs.json 或从备份恢复后重试。")
    return state


def _card(data: dict) -> Card:
    try:
        return Card.from_dict(data["fsrs"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ToolError("复习卡片数据无效；请检查或恢复 .study/srs.json 后重试。") from exc


def _due_cards(study: Study):
    clock = _clock()
    cards = [(key, data, _card(data)) for key, data in _state(study)["cards"].items()]
    return sorted((entry for entry in cards if entry[2].due <= clock), key=lambda entry: (entry[2].due, entry[0]))


def due_count(study: Study) -> int:
    return len(_due_cards(study))


def due(study: Study, limit: int = 20) -> list[dict]:
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
        raise ToolError("limit 须为非负整数；请重新指定复习数量。")
    result = []
    for key, data, card in _due_cards(study)[:limit]:
        note = notes.get_note(study, data["note"])
        fields = note["frontmatter"]
        result.append({"card": key, "note": data["note"], "type": data["type"],
                       "due": card.due.isoformat(), "title": fields.get("title", data["note"]),
                       "path": note["path"], "kind": fields.get("kind"),
                       "question": _STYLES[data["type"]]})
    return result


def srs_add(note: str, types: list[str] | None = None) -> dict:
    study = context.get_study()
    notes.get_note(study, note)
    types = ["explain"] if types is None else types
    if not isinstance(types, list) or not types or any(not isinstance(t, str) or t not in _STYLES for t in types):
        raise ToolError("types 须为 explain、apply、recall 组成的非空列表。")
    added, keys = [], []
    with store.file_lock(study.srs_json):
        state = _state(study)
        for kind in dict.fromkeys(types):
            key = f"{note}:{kind}"
            keys.append(key)
            if key in state["cards"]:
                continue
            card_id = int(store.sha256_text(key)[:15], 16)
            data = {"note": note, "type": kind, "fsrs": Card(card_id=card_id, due=_clock()).to_dict()}
            active = study.active_id()
            if active:
                data["course"] = active
            state["cards"][key] = data
            added.append(key)
        if added:
            store.write_json(study.srs_json, state)
    return notes.refresh_pages({"cards": keys, "added": added}, study)


def srs_due(limit: int = 10) -> dict:
    return {"cards": due(context.get_study(), limit)}


def srs_review(card: str, rating: int | str) -> dict:
    if isinstance(rating, bool):
        raise ToolError("rating 须为 1–4 或 again/hard/good/easy；请按回忆情况评分。")
    try:
        grade = _RATINGS[rating.lower()] if isinstance(rating, str) and rating.lower() in _RATINGS else Rating(int(rating))
        if not isinstance(rating, (str, int)):
            raise ValueError("rating")
    except (KeyError, TypeError, ValueError) as exc:
        raise ToolError("rating 须为 1–4 或 again/hard/good/easy；请按回忆情况评分。") from exc
    study = context.get_study()
    with store.file_lock(study.srs_json):
        state = _state(study)
        data = state["cards"].get(card)
        if data is None:
            raise ToolError("找不到此复习卡；请先 srs_due 查询 card，或用 srs_add 创建。")
        previous = _card(data)
        clock = _clock()
        if previous.last_review is not None and clock < previous.last_review:
            raise ToolError("复习时间早于上次记录；请检查 STUDY_NOW 或系统时钟。")
        updated, review = Scheduler().review_card(previous, grade, review_datetime=clock)
        data["fsrs"] = updated.to_dict()
        store.write_json(study.srs_json, state)
        store.append_jsonl(study.srs_log, {"card": card, "note": data["note"], "type": data["type"],
                                         "at": clock.isoformat(), "rating": int(grade),
                                         "review": review.to_dict(), "due": updated.due.isoformat()})
    result = {"card": card, "rating": int(grade), "due": updated.due.isoformat()}
    return notes.refresh_pages(result, study)


def register(mcp: MCPServer) -> None:
    @mcp.tool(name="srs_add")
    def add_tool(note: str, types: list[str] = ["explain"]) -> dict:
        """为已有笔记 id 添加库级复习卡；types 为 explain（复习时出综合题）/apply/recall，重复添加不重置进度。"""
        return srs_add(note, types)

    @mcp.tool(name="srs_due")
    def due_tool(limit: int = 10) -> dict:
        """按到期时间查询待复习卡，包含笔记标题、路径、种类和提问方式。"""
        return srs_due(limit)

    @mcp.tool(name="srs_review")
    def review_tool(card: str, rating: int | str) -> dict:
        """记录复习并计算下次到期时间；card 来自 srs_due，rating 为 1–4 或 again/hard/good/easy。"""
        return srs_review(card, rating)
