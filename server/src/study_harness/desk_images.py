"""校验并保存书桌对话里的附图。"""

from __future__ import annotations

import base64
import re
from io import BytesIO
from pathlib import Path
from struct import error as StructError

from PIL import Image

from .store import atomic_write_bytes, sha256_bytes

IMAGE_DIR = Path(".claude") / "desk-images"
MAX_IMAGES = 4
MAX_BYTES = 3_750_000
_FORMATS = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp", "GIF": "image/gif"}
_EXTENSIONS = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/gif": "gif"}
_MEDIA_TYPES = {ext: media_type for media_type, ext in _EXTENSIONS.items()}
_NAME = re.compile(r"[0-9a-f]{16}\.(png|jpg|webp|gif)")
_FORMAT_ERROR = "图片格式不对：只支持 PNG、JPEG、WebP、GIF。"
_SIZE_ERROR = "图片尺寸太大了。"
_DATA_ERROR = "图片数据不对。"


def check(data: bytes, media_type: str) -> str:
    """验证图片的格式、大小与尺寸，返回标准媒体类型。"""
    if len(data) > MAX_BYTES:
        raise ValueError("图片太大了，最多 3.7 MB。")
    try:
        with Image.open(BytesIO(data), formats=list(_FORMATS)) as image:
            detected = _FORMATS.get(image.format or "", "")
            width, height = image.size
            oversized = max(width, height) > 8000
            if not oversized:
                image.verify()
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError(_SIZE_ERROR) from exc
    except (OSError, SyntaxError, ValueError, EOFError, StructError, IndexError) as exc:
        raise ValueError(_FORMAT_ERROR) from exc
    if not detected or media_type.strip().lower() != detected:
        raise ValueError(_FORMAT_ERROR)
    if oversized:
        raise ValueError(_SIZE_ERROR)
    return detected


def _store_checked(root: Path, data: bytes, media_type: str) -> str:
    name = f"{sha256_bytes(data)[:16]}.{_EXTENSIONS[media_type]}"
    target = root / IMAGE_DIR / name
    if not target.is_file():
        atomic_write_bytes(target, data)
    return name


def store(root: Path, data: bytes, media_type: str) -> str:
    """按内容哈希保存校验通过的图片，复用已有文件。"""
    return _store_checked(root, data, check(data, media_type))


def path(root: Path, name: str) -> tuple[Path, str]:
    """按图片 id 查找本地文件和媒体类型。"""
    match = _NAME.fullmatch(name)
    if match is None:
        raise KeyError(name)
    target = root / IMAGE_DIR / name
    if not target.is_file():
        raise KeyError(name)
    return target, _MEDIA_TYPES[match[1]]


def prepare_uploads(root: Path, images: object) -> list[dict]:
    """校验请求里的全部附图，然后保存并整理成 Claude Code 需要的字段。"""
    if not isinstance(images, list):
        raise ValueError(_DATA_ERROR)
    if len(images) > MAX_IMAGES:
        raise ValueError(f"最多附 {MAX_IMAGES} 张图。")
    checked = []
    for image in images:
        if not isinstance(image, dict) or not isinstance(data := image.get("data"), str):
            raise ValueError(_DATA_ERROR)
        label = image.get("label", "")
        if not isinstance(label, str) or len(label) > 200:
            raise ValueError("图片标签须为不超过 200 字的文字。")
        if data.startswith("data:"):
            prefix, comma, data = data.partition(",")
            if not (comma and prefix.startswith("data:image/") and prefix.endswith(";base64")):
                raise ValueError(_DATA_ERROR)
        try:
            raw = base64.b64decode(data, validate=True)
        except ValueError as exc:
            raise ValueError(_DATA_ERROR) from exc
        media_type = image.get("media_type")
        if not isinstance(media_type, str):
            raise ValueError(_FORMAT_ERROR)
        checked.append((raw, check(raw, media_type), data, label))
    return [{"name": _store_checked(root, raw, media_type), "media_type": media_type, "data": data, "label": label}
            for raw, media_type, data, label in checked]
