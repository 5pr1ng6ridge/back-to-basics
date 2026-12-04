import asyncio
import json
import re

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from starlette.testclient import TestClient

from study_harness import notes, paths, server, store, teaching, viewer_http


def test_defaults_override_and_restore(vault):
    root = vault.root
    original = teaching.settings(root)
    assert original["main"] == {"text": store.read_text(paths.HARNESS_DIR / "prompts" / "main.md"), "edited": False}
    assert original["default"] == "interactive"
    assert original["limits"] == {"main": 8000, "prompt": 6000, "name": 20, "hint": 60}
    assert [row["id"] for row in original["modes"]][:2] == ["interactive", "lecture"]
    assert all(row["builtin"] and not row["edited"] for row in original["modes"])
    lecture = original["modes"][1]
    assert lecture["prompt"] and not lecture["prompt"].startswith("---")

    teaching.set_main(root, "守则\r\n下一条\r末尾")
    teaching.save_mode(root, "lecture", "自定讲授", "先听", "连续讲\r\n到底")
    teaching.set_default(root, "lecture")
    assert teaching.settings(root)["main"] == {"text": "守则\n下一条\n末尾", "edited": True}
    assert teaching.course_mode(root, "demo") == {"id": "lecture", "name": "自定讲授", "hint": "先听",
                                                   "prompt": "连续讲\n到底", "builtin": True, "edited": True}
    teaching.set_main(root, original["main"]["text"])
    teaching.save_mode(root, "lecture", lecture["name"], lecture["hint"], lecture["prompt"])
    state = store.read_json(root / ".study" / "teaching.json")
    assert "main" not in state and "lecture" not in state["modes"]
    teaching.save_mode(root, "lecture", lecture["name"], "", "改过")
    teaching.remove_mode(root, "lecture")
    assert teaching.course_mode(root, "demo") == lecture
    for blank in (None, " \r\n"):
        teaching.set_main(root, "改过")
        teaching.set_main(root, blank)
        assert teaching.settings(root)["main"] == original["main"]


def test_custom_modes_and_fallback(vault):
    root = vault.root
    custom = teaching.save_mode(root, None, "口试", "", "逐题口试")
    other = teaching.save_mode(root, None, "复习", "", "练习回顾")
    assert re.fullmatch(r"m-[0-9a-f]{8}", custom["id"])
    assert not custom["builtin"] and not custom["edited"]
    assert teaching.modes(root)[-2:] == [custom, other]
    teaching.set_default(root, other["id"])
    teaching.set_course_mode(root, "demo", custom["id"])
    assert teaching.course_mode(root, "demo") == custom
    teaching.remove_mode(root, custom["id"])
    assert teaching.course_mode(root, "demo") == other
    teaching.remove_mode(root, other["id"])
    assert teaching.course_mode(root, "demo")["id"] == "interactive"
    state = store.read_json(root / ".study" / "teaching.json")
    assert "default" not in state and state["courses"] == {}


@pytest.mark.parametrize("raw", [b"{broken", b"\xff", b"[]", b'{"v": 2}'])
def test_corrupt_file_reads_defaults_and_rejects_writes(vault, raw):
    root = vault.root
    expected = teaching.settings(root)
    state = root / ".study" / "teaching.json"
    state.write_bytes(raw)
    assert teaching.settings(root) == expected
    with pytest.raises(ValueError, match="无法读取.*teaching.json"):
        teaching.set_main(root, "新守则")
    assert state.read_bytes() == raw


def test_malformed_entries_and_validation(vault):
    root = vault.root
    expected = teaching.settings(root)
    state = root / ".study" / "teaching.json"
    store.write_json(state, {"v": 1, "main": [], "default": "lecture", "courses": {"demo": []},
                             "modes": {"lecture": {"name": None}, "bad": False}})
    assert teaching.settings(root) == {**expected, "default": "lecture"}
    assert teaching.course_mode(root, "demo")["id"] == "lecture"
    for fields in ((" ", "", "正文"), ("名称\n下一行", "", "正文"), ("名称", "提示\r", "正文"),
                   ("甲" * 21, "", "正文"), ("名称", "乙" * 61, "正文"), ("名称", "", "丙" * 6001),
                   ("名称", "", " "), (expected["modes"][0]["name"], "", "正文")):
        with pytest.raises(ValueError):
            teaching.save_mode(root, None, *fields)
    with pytest.raises(ValueError, match="8000"):
        teaching.set_main(root, "守" * 8001)
    for op, args in ((teaching.save_mode, ("名称", "", "正文")), (teaching.remove_mode, ()), (teaching.set_default, ())):
        with pytest.raises(KeyError):
            op(root, "unknown", *args)


def test_mcp_course_and_teaching_mode(course, monkeypatch):
    monkeypatch.setattr(viewer_http, "ensure_viewer", lambda course: None)
    monkeypatch.setattr(notes, "refresh_pages", lambda *args: None)
    root = course.study.root
    teaching.set_main(root, "我的守则")
    mcp = server.build()

    def call(tool, **arguments):
        return asyncio.run(mcp.call_tool(tool, arguments))

    result = call("teaching_mode")
    assert not result.is_error
    data = json.loads(result.content[0].text)
    assert data == {"course": course.id, "mode": "interactive", "name": data["modes"][0]["name"],
                    "prompt": teaching.course_mode(root, course.id)["prompt"], "modes": data["modes"],
                    "main": "我的守则"}
    assert all(set(mode) == {"id", "name", "hint"} for mode in data["modes"])
    lecture = data["modes"][1]
    for selector in (lecture["name"], lecture["id"]):
        changed = call("teaching_mode", mode=selector, course=course.id)
        assert not changed.is_error
        mode = json.loads(changed.content[0].text)
        assert mode["mode"] == "lecture" and "main" not in mode
        for tool in ("course_get", "course_open"):
            returned = call(tool, course=course.id)
            assert not returned.is_error
            assert json.loads(returned.content[0].text)["teaching"] == {k: mode[k] for k in ("mode", "name", "prompt")}
    with pytest.raises(ToolError, match="找不到授课模式") as error:
        call("teaching_mode", mode="missing")
    assert all(row["id"] in str(error.value) for row in data["modes"])


def test_http_teaching_settings_and_errors(vault, monkeypatch):
    app = viewer_http.create_app(vault)
    local = TestClient(app, base_url="http://127.0.0.1:4698", client=("127.0.0.1", 50000))
    lan = TestClient(app, base_url="http://192.168.1.5:4698", client=("192.168.1.9", 50000))
    with local, lan:
        before = local.get("/api/teaching").json()
        assert before == teaching.settings(vault.root)
        assert lan.get("/api/teaching").status_code == 401
        assert lan.post("/api/teaching/main", json={"text": "内容"}).status_code == 401
        assert local.post("/api/teaching/main", json={"text": "内容"}, headers={"origin": "http://evil.example"}).status_code == 403
        assert local.post("/api/teaching/main", json={"text": "课程守则"}).json()["main"]["edited"]
        assert local.post("/api/teaching/main", json={"text": None}).json() == before
        saved = local.post("/api/teaching/mode", json={"name": "口试", "hint": "逐题", "prompt": "规则"}).json()
        mode_id = saved.pop("saved")
        assert saved == local.get("/api/teaching").json()
        assert local.post("/api/teaching/default", json={"id": mode_id}).json()["default"] == mode_id
        assert local.post("/api/teaching/course", json={"course": "demo", "mode": "lecture"}).status_code == 200
        course = local.get("/c/demo/api/course").json()["course"]
        assert course["teaching"] == {"mode": "lecture", "modes": teaching.mode_summaries(teaching.modes(vault.root))}
        assert local.post("/api/teaching/remove", json={"id": mode_id}).json() == before
        for action, body in (("main", {}), ("main", {"text": 1}), ("mode", {"name": "", "hint": "", "prompt": "规则"}),
                             ("course", {"course": [], "mode": "lecture"})):
            invalid = local.post(f"/api/teaching/{action}", json=body)
            assert invalid.status_code == 400 and invalid.json()["error"]
        for action, body in (("default", {"id": "missing"}), ("course", {"course": "missing", "mode": "lecture"}), ("other", {})):
            assert local.post(f"/api/teaching/{action}", json=body).status_code == 404

        def timeout(*args):
            raise TimeoutError

        monkeypatch.setattr(store, "file_lock", timeout)
        assert local.post("/api/teaching/main", json={"text": "新守则"}).status_code == 503
