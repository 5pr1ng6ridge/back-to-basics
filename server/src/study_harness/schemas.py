"""JSON Schema validation. harness/schemas/ is the single source of truth (the viewer uses the same files via ajv)."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from jsonschema import Draft202012Validator

from .paths import SCHEMAS_DIR

WIDGET_TYPES = ("lincomb2d", "rowreduce", "predict", "quiz", "figure")


@lru_cache(maxsize=None)
def _validator(kind: str, name: str) -> Draft202012Validator:
    path = SCHEMAS_DIR / kind / f"{name}.schema.json"
    schema = json.loads(path.read_text(encoding="utf-8"))
    return Draft202012Validator(schema)


def _errors(v: Draft202012Validator, obj: Any) -> list[str]:
    out = []
    for e in sorted(v.iter_errors(obj), key=lambda e: list(e.absolute_path)):
        loc = "/".join(str(p) for p in e.absolute_path) or "<root>"
        out.append(f"{loc}: {e.message}")
    return out


def validate_state(name: str, obj: Any) -> list[str]:
    """name: course | index | outline | progress | attempt | keys | srs"""
    return _errors(_validator("state", name), obj)


def validate_widget(widget_type: str, obj: Any) -> list[str]:
    if widget_type not in WIDGET_TYPES:
        return [f"未知组件类型 {widget_type!r}；可用：{', '.join(WIDGET_TYPES)}"]
    return _errors(_validator("widgets", widget_type), obj)
