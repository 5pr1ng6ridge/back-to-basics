"""Claude Code 历史会话的解析、列表与切换。"""

import base64
import json
import os
import re
import uuid
from datetime import datetime
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image
from starlette.testclient import TestClient

from study_harness import desk_chat, desk_history, desk_images, viewer_http

from .test_desk_chat import fake, idle, kinds, log, make, wait  # noqa: F401


@pytest.fixture
def transcripts(vault, tmp_path, monkeypatch):
    config = tmp_path / "claude-config"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(config))
    slug = re.sub(r"[^a-zA-Z0-9]", "-", str(vault.root))
    folder = config / "projects" / slug
    folder.mkdir(parents=True)
    return folder


def row(kind, content, **fields):
    return {"type": kind, "message": {"role": kind, "content": content}, **fields}


def write_transcript(folder, entries, mtime=None, session_id=None):
    path = folder / f"{session_id or uuid.uuid4()}.jsonl"
    path.write_text("".join(json.dumps(entry, ensure_ascii=False) + "\n" for entry in entries), encoding="utf-8")
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


def test_transcripts_dir_slug_and_long_fallback(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    projects = tmp_path / "projects"
    assert desk_history.transcripts_dir(Path("/missing")) is None
    for root, slug in ((Path(r"C:\Users\x\学习库"), "C--Users-x----"),
                       (Path("/vault/📝é学_习"), "-vault-------")):
        folder = projects / slug
        folder.mkdir(parents=True)
        assert desk_history.transcripts_dir(root) == folder

    root = Path("/") / ("a" * 120) / ("b" * 180)
    prefix = "-" + "a" * 120 + "-" + "b" * 78 + "-"
    (projects / (prefix + "file")).touch()
    fallback = projects / (prefix + "hash")
    fallback.mkdir()
    assert desk_history.transcripts_dir(root) == fallback

    shorter = Path("/") / ("a" * 120) / ("b" * 100)
    exact = projects / ("-" + "a" * 120 + "-" + "b" * 100)
    exact.mkdir()
    assert desk_history.transcripts_dir(shorter) == exact


def test_list_sessions_filters_and_summarizes(vault, transcripts):
    first_time = "2026-01-01T10:00:00.000Z"
    old = write_transcript(transcripts, [
        row("user", "   概念\n\t  " + "甲" * 60),
        row("user", "<desk-context>\n页面线索\n</desk-context>\n\n追问"),
    ], mtime=1700000000)
    renamed = write_transcript(transcripts, [
        {"type": "file-history-snapshot", "timestamp": first_time},
        row("assistant", [{"type": "thinking", "thinking": "思考"}], entrypoint="cli"),
        row("user", "原题", entrypoint="sdk-cli", uuid="prompt"),
        row("user", "原题", uuid="prompt"),
        row("user", "忽略", isMeta=True),
        {"type": "custom-title", "customTitle": "旧名"},
        {"type": "custom-title", "customTitle": "新名"},
    ], mtime=1700000001)
    photos = write_transcript(transcripts, [row("user", [
        {"type": "image", "source": {"type": "base64", "data": "aW1hZ2U=", "media_type": "image/png"}},
    ], entrypoint="sdk-cli")], mtime=1700000002)
    write_transcript(transcripts, [row("user", "<local-command-stdout>命令</local-command-stdout>"),
                                   row("user", "[Request interrupted by user for tool use]"),
                                   row("assistant", "回复"), row("user", "   ")], mtime=1700000003)
    write_transcript(transcripts, [row("user", "文件名无效")], mtime=1700000004, session_id="not-a-uuid")
    nested = transcripts / "subagents"
    nested.mkdir()
    write_transcript(nested, [row("user", "不扫描子目录")], mtime=1700000005)

    sessions = desk_history.list_sessions(vault.root)
    assert [entry["id"] for entry in sessions] == [photos.stem, renamed.stem, old.stem]
    assert sessions[0]["title"] == "（图片）" and sessions[0]["entrypoint"] == "sdk-cli"
    assert sessions[1] == {"id": renamed.stem, "title": "新名", "desk": False, "started": first_time,
                           "entrypoint": "cli", "prompts": 1,
                           "updated": datetime.fromtimestamp(1700000001).astimezone().isoformat(timespec="seconds")}
    assert sessions[2]["desk"] and sessions[2]["prompts"] == 2
    assert sessions[2]["title"] == "概念 " + "甲" * 56 + "…" and sessions[2]["started"] is None
    assert desk_history.list_sessions(vault.root, limit=1) == sessions[:1]
    assert desk_history.list_sessions(vault.root, limit=0) == []


def test_summary_cache_checks_mtime_and_size(vault, transcripts, monkeypatch):
    transcript = write_transcript(transcripts, [row("user", "第一问")], mtime=1700000000)
    summarize = desk_history._summary
    calls = []

    def counted(path, mtime_ns):
        calls.append(path)
        return summarize(path, mtime_ns)

    monkeypatch.setattr(desk_history, "_summary", counted)
    first = desk_history.list_sessions(vault.root)
    assert first[0]["title"] == "第一问"
    first[0]["title"] = "外部改动"
    assert desk_history.list_sessions(vault.root)[0]["title"] == "第一问"
    assert calls == [transcript]
    write_transcript(transcripts, [row("user", "第二问")], mtime=1700000000, session_id=transcript.stem)
    assert desk_history.list_sessions(vault.root)[0]["title"] == "第一问"
    os.utime(transcript, (1700000001, 1700000001))
    assert desk_history.list_sessions(vault.root)[0]["title"] == "第二问"
    write_transcript(transcripts, [row("user", "第二问"), row("user", "追问")],
                     mtime=1700000001, session_id=transcript.stem)
    assert desk_history.list_sessions(vault.root)[0]["prompts"] == 2
    assert calls == [transcript] * 3


def test_load_items_rebuilds_transcript(vault, transcripts):
    output = BytesIO()
    Image.new("RGB", (2, 3)).save(output, "PNG")
    raw = output.getvalue()
    image = {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                         "data": base64.b64encode(raw).decode("ascii")}}
    assistant = row("assistant", [{"type": "text", "text": "解答"}, {"type": "thinking", "thinking": "内部"}], uuid="a")
    assistant["message"]["id"] = "same-message"
    tools = row("assistant", [{"type": "tool_use", "id": key, "name": "Read", "input": {"file_path": "讲义.md"}}
                              for key in ("t1", "t2", "t3")], uuid="b")
    tools["message"]["id"] = "same-message"
    synthetic = row("assistant", [{"type": "text", "text": "API 出错"}])
    synthetic["message"]["model"] = "<synthetic>"
    hidden = [row("user", "不显示", **{flag: True}) for flag in
              ("isSidechain", "isMeta", "isCompactSummary", "isVisibleInTranscriptOnly")]
    commands = [row("user", prefix + "命令") for prefix in
                ("<local-command-stdout>", "<command-name>", "<command-message>", "<command-args>", "<bash-input>",
                 "<bash-stdout>")]
    transcript = write_transcript(transcripts, [
        None, {"type": ["user"]}, {"type": "user", "message": "错误结构"},
        row("user", [None, {"type": "text", "text": 123}, {"type": "image", "source": "无效"}]),
        row("user", [image, {"type": "text", "text": "<desk-context>\n> </desk-context>\n附图 1：原书 p.88（学习者在书桌上圈出的部分，图在这条消息里）。\n</desk-context>\n\n提问"}]),
        assistant, tools, assistant,
        row("user", [{"type": "tool_result", "tool_use_id": "t1", "content": "找到了"},
                     {"type": "tool_result", "tool_use_id": "t2", "is_error": True,
                      "content": [{"type": "text", "text": "找不到"}, {"type": "image"}]}]),
        *hidden, *commands, row("assistant", " "),
        row("user", [{"type": "text", "text": "[Request interrupted by user for tool use]"}]), synthetic,
    ])
    with transcript.open("ab") as stream:
        stream.write(b'{"type":"user","message":\xff}\n{"torn":')

    items = desk_history.load_items(vault.root, transcript.stem)
    assert [item["kind"] for item in items] == ["user", "assistant", "tool", "tool", "tool", "notice", "notice"]
    assert all(re.fullmatch(r"[0-9a-f]{10}", item["id"]) for item in items)
    assert items[0]["text"] == "提问" and items[1]["text"] == "解答"
    name = items[0]["images"][0]["id"]
    assert items[0]["images"][0]["label"] == "原书 p.88"
    assert desk_images.path(vault.root, name)[0].read_bytes() == raw
    assert image["source"]["data"] not in json.dumps(items)
    assert items[2]["label"] == "读取 讲义.md" and "讲义.md" in items[2]["input"]
    assert [item["status"] for item in items[2:5]] == ["done", "error", "stopped"]
    assert items[2]["result"] == "找到了" and items[3]["result"] == "找不到\n[图片]"
    assert [(item["text"], item["tone"]) for item in items[-2:]] == [("已停止。", "info"), ("API 出错", "error")]


def test_load_items_keeps_recent_items(vault, transcripts, monkeypatch):
    monkeypatch.setattr(desk_chat, "MAX_ITEMS", 2)
    transcript = write_transcript(transcripts, [row("user", text) for text in ("一", "二", "三")])
    assert [item["text"] for item in desk_history.load_items(vault.root, transcript.stem)] == ["二", "三"]
    with pytest.raises(KeyError):
        desk_history.load_items(vault.root, str(uuid.uuid4()))


def test_session_http_switches_and_resumes(vault, transcripts, fake, monkeypatch):  # noqa: F811
    past = write_transcript(transcripts, [row("user", "旧问题"), row("assistant", "旧回答")])
    chat = make(vault)
    monkeypatch.setattr(desk_chat, "session_for", lambda study: chat)
    app = viewer_http.create_app(vault)
    local = TestClient(app, base_url="http://127.0.0.1:4698", client=("127.0.0.1", 50000))
    lan = TestClient(app, base_url="http://192.168.1.5:4698", client=("192.168.1.9", 50000))
    try:
        with local, lan:
            initial = local.get("/api/chat/sessions").json()
            assert initial["current"] is None and not initial["sessions"][0]["current"]
            assert lan.get("/api/chat/sessions").status_code == 401
            assert lan.post("/api/chat/switch", json={"id": past.stem}).status_code == 401
            assert lan.get("/api/chat/image/0123456789abcdef.png").status_code == 401
            assert local.post("/api/chat/switch", json={"id": past.stem},
                              headers={"origin": "http://evil.example"}).status_code == 403
            for invalid in ("../x", 123, None):
                response = local.post("/api/chat/switch", json={"id": invalid})
                assert response.status_code == 400 and response.json()["error"] == "对话 id 不对。"
            missing = local.post("/api/chat/switch", json={"id": str(uuid.uuid4())})
            assert missing.status_code == 404 and missing.json()["error"] == "找不到这段对话的记录。"

            assert local.post("/api/chat/send", json={"text": "SLOW"}).json()["ok"]
            wait(chat, lambda c: any(i.get("text") == "开始" for i in c.items))
            busy = local.post("/api/chat/switch", json={"id": past.stem})
            assert busy.status_code == 409
            assert local.post("/api/chat/stop", json={}).json()["ok"]
            wait(chat, idle)
            write_transcript(transcripts, [row("user", "目前")], session_id=chat.session_id)
            before = chat.snapshot()
            proc = chat.proc
            assert local.post("/api/chat/switch", json={"id": chat.session_id}).json() == {"ok": True}
            assert chat.snapshot() == before and chat.proc is proc

            (fake / "sessions" / past.stem).write_text("x", encoding="utf-8")
            assert local.post("/api/chat/switch", json={"id": past.stem}).json() == {"ok": True}
            snapshot = chat.snapshot(before["version"], before["epoch"])
            assert snapshot["full"] and snapshot["epoch"] != before["epoch"] and snapshot["model"] is None
            assert before["version"] < snapshot["version"] and chat.proc is None
            assert all(item["v"] <= snapshot["version"] for item in snapshot["items"])
            assert kinds(chat) == [("user", "旧问题"), ("assistant", "旧回答")]
            state = json.loads(chat.state_path.read_text(encoding="utf-8"))
            assert state["started"] and state["session_id"] == past.stem
            listing = local.get("/api/chat/sessions").json()
            assert listing["current"] == past.stem
            assert {entry["id"]: entry["current"] for entry in listing["sessions"]} == {
                past.stem: True, before["session_id"]: False}

            assert local.post("/api/chat/send", json={"text": "接着聊"}).json()["ok"]
            wait(chat, idle)
            args = [line["args"] for line in log(fake) if "args" in line][-1]
            assert args[args.index("--resume") + 1] == past.stem
            assert kinds(chat)[-1] == ("assistant", "收到：接着聊")
    finally:
        chat.close()


def test_skill_commands_count_as_prompts(vault, transcripts):
    def row(text):
        return {"type": "user", "uuid": str(uuid.uuid4()), "timestamp": "2026-11-26T07:51:00Z", "entrypoint": "cli",
                "message": {"role": "user", "content": text}}
    transcript = write_transcript(transcripts, [
        row("<command-name>/effort</command-name>\n<command-message>effort</command-message>\n<command-args>high</command-args>"),
        row("<command-message>study:capture</command-message>\n<command-name>/study:capture</command-name>\n"
            "<command-args>记一下：逆矩阵像撤销</command-args>"),
        row("<command-message>study:teach</command-message>\n<command-name>/study:teach</command-name>"),
    ])
    [summary] = desk_history.list_sessions(vault.root)
    assert summary["title"] == "/study:capture 记一下：逆矩阵像撤销" and summary["prompts"] == 2 and not summary["desk"]
    assert [item["text"] for item in desk_history.load_items(vault.root, transcript.stem)] == [
        "/study:capture 记一下：逆矩阵像撤销", "/study:teach"]
