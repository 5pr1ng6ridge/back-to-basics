"""作答记录与判题；浏览器提交保留到代理下次取回。"""

from __future__ import annotations

from contextlib import nullcontext
from typing import Any
from uuid import uuid4

from . import context, paths, store


_MANUAL = {"text", "explain", "proof", "elimination"}


def record(course, *, unit: str, item: str, kind: str, answer, verdict: str, checker: str,
           via: str, hints: int = 0, detail: str | None = None) -> dict:
    """校验并追加一条作答；viewer 来源初始未读，chat 来源初始已读。"""
    from mcp.server.mcpserver.exceptions import ToolError
    from . import schemas
    row = {
        "id": uuid4().hex[:12], "at": paths.now_iso(), "unit": unit,
        "item": item if item.startswith(unit + "/") else f"{unit}/{item}",
        "kind": kind, "answer": answer, "verdict": verdict, "checker": checker,
        "via": via, "seen": via == "chat", "hints": hints,
    }
    if detail is not None:
        row["detail"] = detail
    errors = schemas.validate_state("attempt", row)
    if errors:
        raise ToolError("作答记录格式不正确：" + "；".join(errors))
    store.append_jsonl(course.attempts_jsonl, row)
    return row


def pending(course, *, mark_seen: bool = True, limit: int | None = None) -> list[dict]:
    """返回未读作答；limit 指定最新条数，默认全部；在同一锁内只标记返回的作答。"""
    if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int) or limit < 0):
        raise ValueError("limit 须为非负整数或 None")
    # Hooks must finish promptly even if another writer holds the log.
    with store.file_lock(course.attempts_jsonl, timeout=0.3) if mark_seen else nullcontext():
        rows = store.read_jsonl(course.attempts_jsonl)
        unseen = [row for row in rows if not row.get("seen", True)]
        if limit is not None:
            unseen = sorted(unseen, key=lambda row: row.get("at", ""), reverse=True)[:limit]
        result = [dict(row) for row in unseen]
        if mark_seen and unseen:
            for row in unseen:
                row["seen"] = True
            store.rewrite_jsonl(course.attempts_jsonl, rows)
        return result


def pending_count(course) -> int:
    """未读阅读器作答数；不修改记录。"""
    return len(pending(course, mark_seen=False))


def latest_by_item(course, unit: str) -> dict:
    """按题目恢复最近的浏览器答案，缺少时采用聊天答案，判定取自最新记录。"""
    items = {}
    viewer_answers = {}
    prefix = unit + "/"
    for row in store.read_jsonl(course.attempts_jsonl):
        if row.get("unit") != unit:
            continue
        item = row["item"].removeprefix(prefix)
        previous = items.get(item, {})
        via_viewer = row.get("via") == "viewer"
        via_chat = row.get("via") == "chat"
        if via_viewer:
            viewer_answers[item] = row.get("answer")
        items[item] = {
            "answer": viewer_answers[item] if item in viewer_answers else row.get("answer"),
            "verdict": row["verdict"], "detail": row.get("detail"), "at": row["at"],
            "count": previous.get("count", 0) + int(via_viewer),
            "reviewed": via_chat,
            "from_chat": via_chat and item not in viewer_answers,
        }
    return items


def _grade(kind: str, answer, expected, *, vars=None, tol=None) -> dict:
    if kind in _MANUAL:
        return {"verdict": "pending", "checker": "none", "detail": "此类作答需要导师在聊天中审阅。"}
    try:
        from . import mathcheck
    except ImportError:
        return {"verdict": "pending", "checker": "none", "detail": "判题模块暂不可用，请导师在聊天中审阅。"}
    result = mathcheck.check(kind, answer, expected, vars=vars, tol=tol)
    return {
        "verdict": "pending" if result.get("ok") is None else "correct" if result["ok"] else "partial" if result.get("partial") else "incorrect",
        "checker": "exact" if kind == "mcq" else "sympy", "detail": result.get("detail"),
    }


def grade_with_keys(course, unit: str, item_local_id: str, kind: str, answer) -> dict:
    """用服务器答案键判题，返回 verdict/checker/detail，不返回答案键。"""
    if kind in _MANUAL:
        return _grade(kind, answer, None)
    from . import lint
    # predict(text) also needs manual review even though its submitted kind is predict.
    for widget_type, obj, _, _ in lint.extract_widgets(store.read_text(course.lesson_md(unit), "")):
        if obj and obj.get("id") == item_local_id and widget_type == "predict" and obj.get("kind") == "text":
            return _grade("text", answer, None)
    keys = store.read_json(course.lesson_keys(unit), {}) or {}
    key = keys.get("items", {}).get(item_local_id)
    if not key:
        return {"verdict": "pending", "checker": "none", "detail": "尚无答案键，请导师在聊天中审阅。"}
    return _grade(key["kind"], answer, key["expected"], vars=key.get("vars"), tol=key.get("tol"))


def attempt_record(unit: str, item: str, kind: str, answer: Any, expected: Any = None,
                   hints: int = 0, verdict: str | None = None, detail: str | None = None) -> dict:
    """记录聊天作答。item 用讲义里题目组件的 id，作答和判定会显示在讲义那道题下面。

    优先使用导师 verdict，其次 expected、答案键，文本与证明留给导师审阅。
    """
    course = context.get_course()
    local_id = item.removeprefix(unit + "/")
    if verdict is not None:
        grade = {"verdict": verdict, "checker": "agent", "detail": detail}
    elif expected is not None:
        grade = _grade(kind, answer, expected)
    else:
        grade = grade_with_keys(course, unit, local_id, kind, answer)
    if detail is not None:
        grade["detail"] = detail
    row = record(course, unit=unit, item=local_id, kind=kind, answer=answer,
                 hints=hints, via="chat", **grade)
    try:
        md = store.read_text(course.lesson_md(unit))
    except FileNotFoundError:
        warning = (f"单元 {unit} 还没有讲义：作答已记下，但不会显示在讲义里。"
                   f"要让它留在讲义里，先用 lesson_save 写入 id 为 {local_id} 的题目组件，再用同一个 id 记录。")
    else:
        from . import lint
        if any(obj and obj.get("id") == local_id for _, obj, _, _ in lint.extract_widgets(md)):
            return row
        warning = (f"讲义里没有 id 为 {local_id} 的题目组件：作答已记下，但不会显示在讲义里。"
                   '要让它留在讲义里，先用 lesson_save(mode="section") 把这道题写成组件，再用同一个 id 记录。')
    return {**row, "warnings": [warning]}


def attempts_pending(course: str | None = None) -> dict:
    """取回并标记已读的阅读器作答，附上组件题目；course 可指定课程 id，默认当前课程。"""
    course = context.get_course(course)
    from . import lint
    rows = pending(course)
    prompts = {}
    for row in rows:
        unit = row["unit"]
        if unit not in prompts:
            prompts[unit] = {
                obj["id"]: obj.get("prompt", obj.get("title", ""))
                for _, obj, _, _ in lint.extract_widgets(store.read_text(course.lesson_md(unit), ""))
                if obj and "id" in obj
            }
        row["prompt"] = prompts[unit].get(row["item"].removeprefix(unit + "/"), "")
    return {"attempts": rows}


def register(mcp) -> None:
    mcp.tool()(attempt_record)
    mcp.tool()(attempts_pending)
