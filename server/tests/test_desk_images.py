"""书桌附图的请求校验、保存、协议转发和读取。"""

import base64
import hashlib
import json
from io import BytesIO

import pytest
from PIL import Image
from starlette.testclient import TestClient

from study_harness import desk_chat, desk_images, viewer_http

from .test_desk_chat import fake, idle, log, make, wait  # noqa: F401


def picture(format="PNG", size=(2, 3)):
    output = BytesIO()
    Image.new("RGB", size).save(output, format)
    return output.getvalue()


def encoded(data):
    return base64.b64encode(data).decode("ascii")


@pytest.mark.parametrize(("format", "extension", "media_type"), [
    ("PNG", "png", "image/png"), ("JPEG", "jpg", "image/jpeg"),
    ("WEBP", "webp", "image/webp"), ("GIF", "gif", "image/gif"),
])
def test_image_check_and_store(tmp_path, format, extension, media_type, monkeypatch):
    data = picture(format)
    name = hashlib.sha256(data).hexdigest()[:16] + f".{extension}"
    assert desk_images.check(data, media_type.upper()) == media_type
    assert desk_images.store(tmp_path, data, media_type) == name
    assert desk_images.path(tmp_path, name) == (tmp_path / desk_images.IMAGE_DIR / name, media_type)

    def unexpected_write(*args):
        pytest.fail("同一张图重复写入")

    monkeypatch.setattr(desk_images, "atomic_write_bytes", unexpected_write)
    assert desk_images.store(tmp_path, data, media_type) == name


@pytest.fixture
def image_chat(vault, fake, monkeypatch):  # noqa: F811
    chat = make(vault)
    monkeypatch.setattr(desk_chat, "session_for", lambda study: chat)
    try:
        with TestClient(viewer_http.create_app(vault), base_url="http://127.0.0.1:4698",
                        client=("127.0.0.1", 50000)) as client:
            yield chat, client, fake
    finally:
        chat.close()


def test_send_and_read_images(vault, image_chat):
    chat, client, fake_home = image_chat
    data = picture()
    png = encoded(data)
    jpg = encoded(picture("JPEG"))
    response = client.post("/api/chat/send", json={"text": "", "images": [
        {"data": f"data:image/png;base64,{png}", "media_type": "image/png", "label": "题目截图"},
        {"data": jpg, "media_type": "image/jpeg"},
    ]})
    assert response.status_code == 200
    wait(chat, idle)
    content = [event["user"] for event in log(fake_home) if "user" in event][0]
    assert content[:2] == [
        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": png}},
        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": jpg}},
    ]
    assert len(content) == 3 and content[-1]["type"] == "text"
    context, closing, text = content[-1]["text"].partition("</desk-context>")
    assert context.startswith("<desk-context>\n") and closing and text == "\n\n请看我圈出的这块。"
    assert "附图 1：题目截图（学习者在书桌上圈出的部分，图在这条消息里）。" in context
    assert "附图 2：书桌上圈出的区域（学习者在书桌上圈出的部分，图在这条消息里）。" in context

    item = chat.snapshot()["items"][0]
    name = hashlib.sha256(data).hexdigest()[:16] + ".png"
    assert item["text"] == "" and item["images"][0] == {"id": name, "label": "题目截图"}
    assert item["images"][1].keys() == {"id"}
    state = chat.state_path.read_text(encoding="utf-8")
    assert json.loads(state)["items"][0]["images"] == item["images"]
    assert all(value not in json.dumps(item) and value not in state for value in (png, jpg))
    assert (vault.root / desk_images.IMAGE_DIR / name).read_bytes() == data

    image = client.get(f"/api/chat/image/{name}")
    assert image.status_code == 200 and image.content == data
    assert image.headers["content-type"] == "image/png"
    assert image.headers["x-content-type-options"] == "nosniff"
    assert image.headers["content-security-policy"] == "default-src 'none'"
    assert image.headers["cache-control"] == "private, max-age=31536000, immutable"
    for invalid in ("", "another/" + name, name.upper(), name.removesuffix("png") + "svg", "0000000000000000.png"):
        missing = client.get(f"/api/chat/image/{invalid}")
        assert missing.status_code == 404 and missing.json() == {"error": "找不到这张图。"}


def test_send_rejects_invalid_images(vault, image_chat):
    chat, client, _ = image_chat
    png = {"data": encoded(picture()), "media_type": "image/png"}
    fmt_error = "图片格式不对：只支持 PNG、JPEG、WebP、GIF。"
    for images, error in (
        ([png] * (desk_images.MAX_IMAGES + 1), "最多附 4 张图。"),
        ([png, dict(png, data="%%=")], "图片数据不对。"),
        ([dict(png, data=encoded(b"plain text"))], fmt_error),
        ([dict(png, media_type="image/jpeg")], fmt_error),
        ([dict(png, data=encoded(picture(size=(8001, 1))))], "图片尺寸太大了。"),
        ([dict(png, label="字" * 201)], "图片标签须为不超过 200 字的文字。"),
        (None, "图片数据不对。"),
        ([], "先写点什么再发。"),
    ):
        response = client.post("/api/chat/send", json={"text": " ", "images": images})
        assert response.status_code == 400 and response.json() == {"error": error}
    assert not (vault.root / desk_images.IMAGE_DIR).exists()
    assert chat.proc is None and chat.snapshot()["items"] == []
    with pytest.raises(ValueError, match=r"图片太大了，最多 3\.7 MB。"):
        desk_images.check(bytes(desk_images.MAX_BYTES + 1), "image/png")
    with pytest.raises(ValueError, match=fmt_error):
        desk_images.check(picture()[:-15], "image/png")


def test_resend_keeps_images_when_resume_fails(image_chat):
    chat, client, fake_home = image_chat
    assert client.post("/api/chat/send", json={"text": "开始"}).status_code == 200
    wait(chat, idle)
    old = chat.session_id
    (fake_home / "sessions" / old).unlink()
    assert chat.release()

    data = encoded(picture())
    response = client.post("/api/chat/send", json={"text": "接着聊", "images": [{"data": data, "media_type": "image/png"}]})
    assert response.status_code == 200
    wait(chat, idle)
    assert chat.session_id != old
    rows = log(fake_home)
    assert ["--resume", old] == [event["args"] for event in rows if "args" in event][-2][-2:]
    users = [event["user"] for event in rows if "user" in event]
    assert isinstance(users[0], str)
    assert users[-1][0]["source"]["data"] == data and users[-1][-1]["text"].endswith("\n\n接着聊")
    assert chat.snapshot()["items"][-1]["text"] == "收到：接着聊"
