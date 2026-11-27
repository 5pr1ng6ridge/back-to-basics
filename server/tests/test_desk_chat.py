"""书桌侧边栏会话：用 tests/fake_claude.py 代替真正的 Claude Code 跑完整流程。"""

import json
import sys
import time
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from study_harness import desk_chat, viewer_http

FAKE = Path(__file__).with_name("fake_claude.py")


@pytest.fixture
def fake(monkeypatch, tmp_path):
    home = tmp_path / "fake-claude"
    monkeypatch.setenv("FAKE_CLAUDE_DIR", str(home))
    monkeypatch.setattr(desk_chat, "STOP_GRACE", 2.0)
    desk_chat.reset_for_tests()
    yield home
    desk_chat.reset_for_tests()


def make(vault, **kw) -> desk_chat.ChatSession:
    return desk_chat.ChatSession(vault.root, command=[sys.executable, str(FAKE)], **kw)


def wait(chat, check, timeout=15.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with chat.lock:
            if check(chat):
                return
        time.sleep(0.02)
    raise AssertionError(f"等待超时：{chat.snapshot()}")


def idle(chat):
    return not chat.busy


def kinds(chat):
    return [(it["kind"], it.get("text") or it.get("status")) for it in chat.snapshot()["items"]]


def log(home):
    return [json.loads(line) for line in (home / "log.jsonl").read_text(encoding="utf-8").splitlines()]


def test_send_streams_reply_and_keeps_one_process(vault, fake):
    chat = make(vault)
    chat.send("你好", "<desk-context>\n正在看书桌首页。\n</desk-context>", "书桌首页")
    wait(chat, idle)
    items = chat.snapshot()["items"]
    assert [(i["kind"], i["text"]) for i in items] == [("user", "你好"), ("assistant", "收到：你好")]
    assert items[0]["context"] == "书桌首页" and chat.model == "fake-model"
    first = chat.proc
    chat.send("第二句")
    wait(chat, idle)
    assert chat.proc is first and chat.turns == 2
    rows = log(fake)
    starts = [r for r in rows if "args" in r]
    assert len(starts) == 1 and "--session-id" in starts[0]["args"] and starts[0]["cwd"] == str(vault.root)
    assert "--permission-prompt-tool" in starts[0]["args"] and "--append-system-prompt-file" in starts[0]["args"]
    assert rows[1]["user"].startswith("<desk-context>") and rows[1]["user"].endswith("你好")
    chat.close()


def test_incremental_snapshot_and_epoch(vault, fake):
    chat = make(vault)
    base = chat.snapshot()
    chat.send("一")
    wait(chat, idle)
    delta = chat.snapshot(base["version"], base["epoch"])
    assert not delta["full"] and {i["kind"] for i in delta["items"]} == {"user", "assistant"}
    assert chat.snapshot(delta["version"], delta["epoch"])["items"] == []
    assert chat.snapshot(delta["version"], "other")["full"]
    chat.close()


def test_permission_allow_and_deny(vault, fake):
    chat = make(vault)
    chat.send("请 WRITE 一个文件")
    wait(chat, lambda c: c.phase == "permission")
    permission = next(i for i in chat.snapshot()["items"] if i["kind"] == "permission")
    assert permission["tool"] == "Write" and permission["label"] == "写入 hello.txt"
    chat.decide(permission["id"], "allow")
    wait(chat, idle)
    assert (vault.root / "hello.txt").read_text(encoding="utf-8") == "hi"
    control = next(r["control"] for r in log(fake) if "control" in r)["response"]["response"]
    assert control["behavior"] == "allow" and "updatedPermissions" not in control
    tool = next(i for i in chat.snapshot()["items"] if i["kind"] == "tool")
    assert tool["status"] == "done" and kinds(chat)[-1] == ("assistant", "写好了。")
    with pytest.raises(KeyError):
        chat.decide(permission["id"], "allow")

    (vault.root / "hello.txt").unlink()
    chat.send("再 WRITE 一次")
    wait(chat, lambda c: c.phase == "permission")
    pending = [i for i in chat.snapshot()["items"] if i["kind"] == "permission" and i["status"] == "pending"]
    chat.decide(pending[0]["id"], "deny")
    wait(chat, idle)
    assert not (vault.root / "hello.txt").exists() and kinds(chat)[-1] == ("assistant", "那就不写。")
    chat.close()


def test_interrupt_and_busy(vault, fake):
    chat = make(vault)
    chat.send("SLOW 一点")
    wait(chat, lambda c: any(i.get("text") == "开始" for i in c.items))
    with pytest.raises(desk_chat.Busy):
        chat.send("插话")
    with pytest.raises(desk_chat.Busy):
        chat.reset()
    assert chat.interrupt()
    wait(chat, idle)
    assert kinds(chat)[-1] == ("notice", "已停止。")
    assert not any(i.get("streaming") for i in chat.items)
    assert not chat.interrupt()
    chat.close()


def test_crash_is_reported_and_next_send_resumes(vault, fake):
    chat = make(vault)
    chat.send("CRASH")
    wait(chat, idle)
    notice = chat.snapshot()["items"][-1]
    assert notice["kind"] == "notice" and notice["tone"] == "error" and "boom" in notice["text"]
    sid = chat.session_id
    chat.send("还在吗")
    wait(chat, idle)
    starts = [r["args"] for r in log(fake) if "args" in r]
    assert starts[-1][starts[-1].index("--resume") + 1] == sid
    assert kinds(chat)[-1] == ("assistant", "收到：还在吗")
    chat.close()


def test_state_persists_and_missing_session_starts_over(vault, fake):
    chat = make(vault)
    chat.send("记住我")
    wait(chat, idle)
    chat.close()
    state = json.loads((vault.root / desk_chat.STATE_FILE).read_text(encoding="utf-8"))
    assert state["started"] and [i["kind"] for i in state["items"]] == ["user", "assistant"]

    again = make(vault)
    assert again.session_id == chat.session_id and len(again.snapshot()["items"]) == 2
    again.send("接着聊")
    wait(again, idle)
    starts = [r["args"] for r in log(fake) if "args" in r]
    assert "--resume" in starts[-1] and kinds(again)[-1] == ("assistant", "收到：接着聊")
    again.close()

    # 会话记录在这台电脑上不存在了：自动换新会话并重发这一句。
    for path in (fake / "sessions").iterdir():
        path.unlink()
    third = make(vault)
    old = third.session_id
    third.send("换电脑了")
    wait(third, idle)
    assert third.session_id != old
    texts = [i.get("text") for i in third.snapshot()["items"]]
    assert "这台电脑上找不到原来的会话记录，已经换成新会话。" in texts and texts[-1] == "收到：换电脑了"
    third.close()


def test_reset_starts_new_session_and_release(vault, fake):
    chat = make(vault)
    chat.send("一")
    wait(chat, idle)
    old, epoch = chat.session_id, chat.epoch
    assert chat.release() and chat.proc is None and not chat.release()
    chat.reset()
    snap = chat.snapshot()
    assert snap["items"] == [] and snap["epoch"] != epoch and snap["session_id"] is None and chat.session_id != old
    chat.send("二")
    wait(chat, idle)
    starts = [r["args"] for r in log(fake) if "args" in r]
    assert starts[-1][starts[-1].index("--session-id") + 1] == chat.session_id
    chat.close()


def test_idle_process_is_closed(vault, fake):
    chat = make(vault, idle_seconds=0.3)
    chat.send("一")
    wait(chat, idle)
    wait(chat, lambda c: c.proc is None, timeout=5)
    chat.send("二")
    wait(chat, idle)
    assert kinds(chat)[-1] == ("assistant", "收到：二")
    chat.close()


def test_missing_claude_reports_error(vault, fake):
    chat = desk_chat.ChatSession(vault.root, command=[str(vault.root / "no-such-claude")])
    chat.send("你好")
    assert not chat.busy and chat.snapshot()["items"][-1]["tone"] == "error"


def test_tool_labels(vault):
    root = vault.root
    assert desk_chat.tool_label("Read", {"file_path": str(root / "知识笔记" / "a.md")}, root) == "读取 知识笔记/a.md"
    assert desk_chat.tool_label("Bash", {"command": "ls\n  -la"}) == "运行 ls -la"
    assert desk_chat.tool_label("mcp__plugin_study_study__lesson_get", {"unit": "u2.5"}) == "学习库 · lesson_get u2.5"
    assert desk_chat.tool_label("Unknown", {}) == "Unknown"


def test_describe_context(course):
    study = course.study
    from study_harness import store
    store.write_yaml(course.outline_yaml, {"v": 1, "course": course.id, "units": [
        {"id": "u1", "title": "消元", "pages": {"sid": "demo-book", "printed": [78, 80]}}]})
    text, label = desk_chat.describe_context(study, {
        "page": "lesson", "course": "demo", "unit": "u1", "heading": "主元",
        "source": {"sid": "demo-book", "pdf": 99}, "selection": "选中的一句"})
    assert text.startswith("<desk-context>") and "unit=u1" in text and "小节「主元」" in text
    assert f"讲义文件 {course.lesson_md('u1').relative_to(study.root).as_posix()}，" in text
    assert "印刷页 79（PDF 第 99 页）" in text and "> 选中的一句" in text
    assert label == "消元 · 原书 p.79 · 选中的文字"
    assert desk_chat.describe_context(study, {"page": "lesson", "course": "nope", "unit": "x"}) == ("", "")
    assert desk_chat.describe_context(study, "garbage") == ("", "")
    assert desk_chat.describe_context(study, {"source": {"sid": "../x", "pdf": 1}}) == ("", "")


# ---------------------------------------------------------------- HTTP

def test_chat_http_flow_is_local_only(vault, fake, monkeypatch):
    chat = make(vault)
    monkeypatch.setattr(desk_chat, "session_for", lambda study: chat)
    app = viewer_http.create_app(vault)
    local = TestClient(app, base_url="http://127.0.0.1:4698", client=("127.0.0.1", 50000))
    lan = TestClient(app, base_url="http://192.168.1.5:4698", client=("192.168.1.9", 50000))
    with local, lan:
        assert local.get("/api/chat").json()["ready"]
        assert lan.get("/api/chat").status_code == 403
        assert lan.post("/api/chat/send", json={"text": "hi"}).json()["local_only"]
        # 本机地址但 Host 不是本机名字（DNS 重绑定）；别的网页代发（Origin 不对 / 不是 JSON）。
        assert local.get("/api/chat", headers={"host": "evil.example:4698"}).status_code == 403
        assert local.post("/api/chat/send", json={"text": "hi"}, headers={"origin": "http://evil.example"}).status_code == 403
        assert local.post("/api/chat/send", content="text=hi",
                          headers={"content-type": "text/plain"}).status_code == 403
        assert local.post("/api/chat/send", json={"text": "  "}).status_code == 400
        assert local.post("/api/chat/send", json={"text": "x" * (desk_chat.MAX_TEXT + 1)}).status_code == 400

        response = local.post("/api/chat/send", json={"text": "你好", "context": {"page": "home"}},
                              headers={"origin": "http://127.0.0.1:4698"})
        assert response.json() == {"ok": True, "context": "书桌首页"}
        wait(chat, idle)
        assert kinds(chat)[-1] == ("assistant", "收到：你好")
        assert local.post("/api/chat/decide", json={"id": "nope", "decision": "allow"}).status_code == 404
        assert local.post("/api/chat/decide", json={"id": "nope", "decision": "maybe"}).status_code == 400
        assert local.post("/api/chat/stop", json={}).json() == {"ok": False}
        assert local.post("/api/chat/other", json={}).status_code == 404
        assert local.post("/api/chat/new", json={}).json() == {"ok": True}
        assert local.get("/api/chat").json()["items"] == []
    chat.close()


def test_chat_events_stream(vault, fake):
    import asyncio
    chat = make(vault)

    class Request:
        calls = 0

        async def is_disconnected(self):
            self.calls += 1
            return self.calls > 3

    async def run():
        stream = viewer_http._chat_events(Request(), chat)
        first = await anext(stream)
        assert first.startswith("event: chat\n")
        assert json.loads(first.split("data: ", 1)[1])["full"]
        rest = [event async for event in stream]
        assert rest == []

    asyncio.run(run())


def test_cite_redirects_to_page_image(vault):
    with TestClient(viewer_http.create_app(vault), follow_redirects=False) as client:
        response = client.get("/api/cite/demo-book/78")
        assert response.status_code == 307 and response.headers["location"] == "/api/page/demo-book/98.png"
        assert client.get("/api/cite/demo-book/9999").status_code == 404
        assert client.get("/api/cite/..%2Fx/1").status_code == 404
