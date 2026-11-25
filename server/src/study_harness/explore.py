"""Course-independent topics and a vault-global question queue."""

from __future__ import annotations

from uuid import uuid4

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import context, paths, schemas, store


def topic_create(title: str, question: str, concepts: list[str] | None = None,
                 related: list[dict] | None = None) -> dict:
    if not isinstance(title, str) or not title.strip() or not isinstance(question, str) or not question.strip():
        raise ToolError("请提供非空主题 title 和原始问题 question。")
    from . import course as courses

    study = context.get_study()
    course = courses.ensure_explore(study)
    with store.file_lock(course.outline_yaml), store.file_lock(course.progress_json):
        outline = course.outline()
        if outline is None:
            outline = {"v": 1, "course": context.EXPLORE_ID, "units": []}
        prefix = f"t-{paths.now():%Y%m%d}-"
        ids = {unit["id"] for unit in outline.get("units", [])}
        numbers = [int(uid[len(prefix):]) for uid in ids
                   if uid.startswith(prefix) and uid[len(prefix):].isdigit()]
        uid = prefix + str(max(numbers, default=0) + 1)
        outline.setdefault("units", []).append({
            "id": uid, "title": title, "chapter": "自由探索", "question": question,
            "concepts": [] if concepts is None else concepts, "related": [] if related is None else related})
        errors = schemas.validate_state("outline", outline)
        if outline.get("course") != context.EXPLORE_ID:
            errors.append("探索大纲的 course 须为 explore。")
        if errors:
            raise ToolError("探索主题格式无效，未保存；请修正参数或已有大纲：" + "；".join(errors))
        progress = course.progress()
        at = paths.now_iso()
        progress.setdefault("units", {})[uid] = {"state": "active", "started": at}
        progress["bookmark"] = {"unit": uid, "step": "explore", "at": at}
        errors = schemas.validate_state("progress", progress)
        if errors:
            raise ToolError("探索进度格式无效，未保存；请修复进度后重试：" + "；".join(errors))
        store.write_yaml(course.outline_yaml, outline)
        store.write_json(course.progress_json, progress)
    study.set_active(context.EXPLORE_ID)
    url = None
    try:
        from . import viewer_http
        url = viewer_http.viewer_url(course, uid)
    except Exception:
        pass  # A viewer failure must not discard a successfully saved topic.
    return {"unit": uid, "course": context.EXPLORE_ID, "url": url}


def question_add(text: str, course: str | None = None, unit: str | None = None) -> dict:
    if not isinstance(text, str) or not text.strip():
        raise ToolError("text 须为非空问题；请填写后重试。")
    study = context.get_study()
    row = {"id": "q-" + uuid4().hex, "at": paths.now_iso(), "text": text, "status": "open"}
    if course is not None or unit is not None:
        selected = study.course(course)
        row["course"] = selected.id
        if unit is not None:
            from . import course as courses
            courses.find_unit(selected, unit)
            row["unit"] = unit
    errors = schemas.validate_state("question", row)
    if errors:
        raise ToolError("问题格式无效，未保存；请修正：" + "；".join(errors))
    store.append_jsonl(study.questions_jsonl, row)  # append_jsonl holds this file's lock.
    return row


def question_list(status: str = "open", limit: int = 50) -> dict:
    if status not in {"open", "done", "dropped"}:
        raise ToolError("status 须为 open、done 或 dropped。")
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
        raise ToolError("limit 须为非负整数；请重新指定问题数量。")
    rows = store.read_jsonl(context.get_study().questions_jsonl)
    return {"questions": [row for row in reversed(rows) if row.get("status") == status][:limit]}


def question_close(id: str, status: str = "done", topic: str | None = None, note: str | None = None) -> dict:
    if status not in {"done", "dropped"}:
        raise ToolError("关闭问题时 status 须为 done 或 dropped。")
    path = context.get_study().questions_jsonl
    with store.file_lock(path):
        rows = store.read_jsonl(path)
        row = next((row for row in rows if row.get("id") == id), None)
        if row is None:
            raise ToolError(f"找不到问题 {id!r}；请先用 question_list 查询 id。")
        row.update(status=status, closed=paths.now_iso())
        if topic is not None:
            row["topic"] = topic
        if note is not None:
            row["note"] = note
        errors = schemas.validate_state("question", row)
        if errors:
            raise ToolError("问题关闭参数无效，未保存；请修正：" + "；".join(errors))
        store.rewrite_jsonl(path, rows)
    return row


def register(mcp: MCPServer) -> None:
    @mcp.tool(name="topic_create")
    def topic_tool(title: str, question: str, concepts: list[str] | None = None,
                   related: list[dict] | None = None) -> dict:
        """创建并切换到自由探索主题；question 为原始问题，concepts 为笔记 id，related 为 course/unit 对象列表；返回主题 id 和查看器 URL。"""
        return topic_create(title, question, concepts, related)

    @mcp.tool(name="question_add")
    def add_tool(text: str, course: str | None = None, unit: str | None = None) -> dict:
        """暂存问题 text；course/unit 可关联来源，均省略则不绑定课程；仅给 unit 时使用当前课程。"""
        return question_add(text, course, unit)

    @mcp.tool(name="question_list")
    def list_tool(status: str = "open", limit: int = 50) -> dict:
        """按状态列出库级问题，最新在前；status 为 open/done/dropped，最多 limit 条。"""
        return question_list(status, limit)

    @mcp.tool(name="question_close")
    def close_tool(id: str, status: str = "done", topic: str | None = None, note: str | None = None) -> dict:
        """关闭问题 id；status 为 done/dropped，可记录解答它的探索主题 id（topic）和说明 note。"""
        return question_close(id, status, topic, note)
