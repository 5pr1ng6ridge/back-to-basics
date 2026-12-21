import asyncio
import json

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from starlette.testclient import TestClient

from study_harness import mathkeys, notes, schemas, server, store, viewer_http

KEYS = [{"tex": "\\sum_{i=1}^{n} a_i", "insert": "\\sum_{#}^{#}", "label": "求和"},
        {"tex": "\\mathbb{E}[X]", "insert": "\\mathbb{E}[#]"}, "\\binom{n}{k}"]


def test_clean_normalises_and_rejects():
    assert mathkeys.clean(None) is None
    assert mathkeys.clean([]) is None
    cleaned = mathkeys.clean(KEYS + [{"tex": "\\binom{n}{k}"}, {"tex": " \\infty ", "insert": "\\infty", "label": " "}])
    assert cleaned == [{"tex": "\\sum_{i=1}^{n} a_i", "insert": "\\sum_{#}^{#}", "label": "求和"},
                       {"tex": "\\mathbb{E}[X]", "insert": "\\mathbb{E}[#]"}, {"tex": "\\binom{n}{k}"}, {"tex": "\\infty"}]
    for bad in ("\\sum", [{"tex": "$x$"}], [{"tex": "x", "insert": "$#$"}], [{"tex": "a", "other": 1}], [{"label": "无"}],
                [{"tex": "x" * 121}], [{"tex": "a", "label": "很" * 17}], [{"tex": f"x_{i}"} for i in range(25)], [3]):
        with pytest.raises(ValueError):
            mathkeys.clean(bad)


def test_save_read_and_restore(course):
    before = store.read_yaml(course.course_yaml)
    assert mathkeys.read(course) is None
    saved = mathkeys.save(course, KEYS)
    meta = store.read_yaml(course.course_yaml)
    assert meta["math_keys"] == saved and mathkeys.read(course) == saved
    assert schemas.validate_state("course", meta) == []
    assert {k: v for k, v in meta.items() if k != "math_keys"} == before
    assert mathkeys.save(course, None) is None
    assert store.read_yaml(course.course_yaml) == before
    # A hand-edited file with a broken list falls back to the built-in set instead of breaking the desk.
    store.write_yaml(course.course_yaml, {**before, "math_keys": [{"tex": "$x$"}]})
    assert mathkeys.read(course) is None


def test_mcp_tool_and_course_get(course, monkeypatch):
    monkeypatch.setattr(viewer_http, "ensure_viewer", lambda course: None)
    monkeypatch.setattr(notes, "refresh_pages", lambda *args: None)
    mcp = server.build()

    def call(tool, **arguments):
        return asyncio.run(mcp.call_tool(tool, arguments))

    result = call("math_keys_set", keys=KEYS, course=course.id)
    assert not result.is_error
    data = json.loads(result.content[0].text)
    assert data["course"] == course.id and not data["builtin"] and len(data["math_keys"]) == 3
    assert json.loads(call("course_get", course=course.id).content[0].text)["math_keys"] == data["math_keys"]
    with pytest.raises(ToolError, match="不要写"):
        call("math_keys_set", keys=[{"tex": "$x$"}])
    assert json.loads(call("math_keys_set", keys=None).content[0].text)["builtin"]
    assert json.loads(call("course_get").content[0].text)["math_keys"] is None


def test_http_keys(vault):
    app = viewer_http.create_app(vault)
    local = TestClient(app, base_url="http://127.0.0.1:4698", client=("127.0.0.1", 50000))
    lan = TestClient(app, base_url="http://192.168.1.5:4698", client=("192.168.1.9", 50000))
    with local, lan:
        assert local.get("/c/demo/api/course").json()["course"]["math_keys"] is None
        body = {"course": "demo", "keys": KEYS}
        assert lan.post("/api/teaching/keys", json=body).status_code == 401
        assert local.post("/api/teaching/keys", json=body, headers={"origin": "http://evil.example"}).status_code == 403
        saved = local.post("/api/teaching/keys", json=body).json()
        assert saved["course"] == "demo" and saved["math_keys"][0]["label"] == "求和"
        assert lan.get("/c/demo/api/course").json()["course"]["math_keys"] == saved["math_keys"]
        for invalid in ({"course": "demo"}, {"course": 1, "keys": None}, {"course": "demo", "keys": [{"tex": "$x$"}]}):
            response = local.post("/api/teaching/keys", json=invalid)
            assert response.status_code == 400 and response.json()["error"]
        assert local.post("/api/teaching/keys", json={"course": "missing", "keys": None}).status_code == 404
        assert local.post("/api/teaching/keys", json={"course": "demo", "keys": None}).json()["math_keys"] is None
