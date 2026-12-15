"""测试用的假 Claude Code：说 stream-json 协议，按消息内容走不同剧本。

FAKE_CLAUDE_DIR 下记录：sessions/<id>（已有会话）、log.jsonl（收到的每条输入和启动参数）。
消息里含 WRITE：先申请 Write 授权；含 SLOW：等书桌发 interrupt；含 CRASH：直接崩溃；其余原样回一句。
"""

import json
import os
import sys
from pathlib import Path

home = Path(os.environ["FAKE_CLAUDE_DIR"])
(home / "sessions").mkdir(parents=True, exist_ok=True)
args = sys.argv[1:]


def arg(name):
    return args[args.index(name) + 1] if name in args else None


def out(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def log(obj):
    with open(home / "log.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


session = arg("--session-id") or arg("--resume") or ""
if not session:
    sys.exit("fake_claude: 需要 --session-id 或 --resume")
log({"args": args, "cwd": os.getcwd(), "desk_chat": os.environ.get("STUDY_DESK_CHAT")})
if arg("--resume") and not (home / "sessions" / session).exists():
    print(f"No conversation found with session ID: {session}", file=sys.stderr)
    out({"type": "result", "subtype": "error_during_execution", "is_error": True, "session_id": session})
    sys.exit(0)
(home / "sessions" / session).write_text("x")
count = 0
mode = arg("--permission-mode") or "default"


def read():
    line = sys.stdin.readline()
    if not line:
        sys.exit(0)
    return json.loads(line)


def text(content, mid):
    out({"type": "stream_event", "event": {"type": "message_start", "message": {"id": mid}}})
    out({"type": "stream_event", "event": {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}})
    half = len(content) // 2
    for piece in (content[:half], content[half:]):
        out({"type": "stream_event", "event": {"type": "content_block_delta", "index": 0,
                                               "delta": {"type": "text_delta", "text": piece}}})
    out({"type": "assistant", "message": {"id": mid, "content": [{"type": "text", "text": content}]}})


def done():
    out({"type": "result", "subtype": "success", "is_error": False, "session_id": session})


while True:
    msg = read()
    if msg.get("type") == "control_request":
        if msg["request"].get("subtype") == "set_permission_mode":
            mode = msg["request"]["mode"]
            log({"mode": mode})
        out({"type": "control_response", "response": {"subtype": "success", "request_id": msg["request_id"], "response": {}}})
        continue
    if msg.get("type") != "user":
        continue
    content = msg["message"]["content"]
    log({"user": content})
    if isinstance(content, list):
        content = "\n".join(block["text"] for block in content if block["type"] == "text")
    count += 1
    out({"type": "system", "subtype": "init", "session_id": session, "model": "fake-model"})
    mid = f"m{count}"
    if "CRASH" in content:
        print("boom", file=sys.stderr)
        sys.exit(3)
    if "WRITE" in content:
        text("我来写。", mid + "a")
        target = os.path.join(os.getcwd(), "hello.txt")
        out({"type": "assistant", "message": {"id": mid + "a", "content": [
            {"type": "tool_use", "id": "t1", "name": "Write", "input": {"file_path": target, "content": "hi"}}]}})
        if mode == "bypassPermissions":
            Path(target).write_text("hi", encoding="utf-8")
            out({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "content": "File created"}]}})
            text("写好了。", mid + "b")
            done()
            continue
        out({"type": "control_request", "request_id": "p1", "request": {
            "subtype": "can_use_tool", "tool_name": "Write", "input": {"file_path": target, "content": "hi"},
            "description": "hello.txt", "tool_use_id": "t1",
            "permission_suggestions": [{"type": "setMode", "mode": "acceptEdits", "destination": "session"}]}})
        reply = read()
        log({"control": reply})
        verdict = reply["response"]["response"]
        if verdict["behavior"] == "allow":
            Path(target).write_text("hi", encoding="utf-8")
            out({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "content": "File created"}]}})
            text("写好了。", mid + "b")
        else:
            out({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "is_error": True,
                                                           "content": verdict.get("message", "")}]}})
            text("那就不写。", mid + "b")
        done()
        continue
    if "SLOW" in content:
        out({"type": "stream_event", "event": {"type": "message_start", "message": {"id": mid}}})
        out({"type": "stream_event", "event": {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}})
        out({"type": "stream_event", "event": {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "开始"}}})
        while True:
            req = read()
            if req.get("type") == "control_request" and req["request"].get("subtype") == "interrupt":
                out({"type": "control_response", "response": {"subtype": "success", "request_id": req["request_id"]}})
                out({"type": "user", "message": {"content": [{"type": "text", "text": "[Request interrupted by user]"}]}})
                out({"type": "result", "subtype": "error_during_execution", "is_error": True, "session_id": session})
                break
        continue
    last = content.strip().splitlines()[-1]
    if last == "COMPACT":
        out({"type": "system", "subtype": "compact_boundary"})
    text(f"收到：{last}", mid)
    done()
