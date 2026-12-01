"""Filesystem locations, path translation, filename sanitizing and the clock."""

from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path

# server/src/study_harness/paths.py -> parents[3] is the harness repo root.
HARNESS_DIR = Path(os.environ.get("STUDY_HARNESS_DIR") or Path(__file__).resolve().parents[3])
SCHEMAS_DIR = HARNESS_DIR / "schemas"
TEMPLATES_DIR = HARNESS_DIR / "templates"
VIEWER_DIR = HARNESS_DIR / "viewer"
VIEWER_DIST = VIEWER_DIR / "dist"
KATEX_LINT = VIEWER_DIR / "scripts" / "katex-lint.mjs"

STUDY_DIRNAME = ".study"

_GIT_BASH_DRIVE = re.compile(r"^/([a-zA-Z])(/|$)")


def to_native(p: str | os.PathLike[str]) -> Path:
    """Accept Windows, POSIX or Git Bash (/c/Users/...) style paths."""
    s = os.fspath(p).strip().strip('"')
    if os.name == "nt":
        m = _GIT_BASH_DRIVE.match(s)
        if m:
            s = f"{m.group(1).upper()}:/{s[m.end():]}"
    return Path(os.path.expanduser(s))


def posix(p: Path) -> str:
    """Forward-slash absolute path for tool output (works for both engines on Windows)."""
    return p.resolve().as_posix()


def find_root(start: Path) -> Path | None:
    """Walk up from start to the first directory that contains .study/."""
    cur = start.resolve()
    for d in (cur, *cur.parents):
        if (d / STUDY_DIRNAME).is_dir():
            return d
    return None


_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f#^\[\]]')
_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def sanitize_filename(name: str, max_len: int = 120) -> str:
    """Make a note title safe as a Windows filename and as an Obsidian link target."""
    s = _FORBIDDEN.sub(" ", name)
    s = re.sub(r"\s+", " ", s).strip().rstrip(". ")
    if not s:
        s = "untitled"
    if s.split(".")[0].upper() in _RESERVED:
        s = "_" + s
    return s[:max_len].rstrip(". ")


def resolve_inside(root: Path, path: str | Path) -> Path:
    """Resolve a path and its symlinks within the given root."""
    root = root.resolve()
    resolved = (root / path).resolve()
    if not resolved.is_relative_to(root):
        raise ValueError("路径超出学习库。")
    return resolved


IMAGE_TYPES = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
    ".svg": "image/svg+xml", ".webp": "image/webp", ".bmp": "image/bmp",
}


def vault_image(root: Path, relative: str) -> tuple[Path, str] | None:
    """Find an image whose requested and resolved paths are visible inside the vault."""
    candidate = Path(relative)
    if (candidate.anchor or "\\" in relative or any(part.startswith(".") for part in relative.split("/"))
            or candidate.suffix.lower() not in IMAGE_TYPES):
        return None
    try:
        root = root.resolve()
        resolved = resolve_inside(root, candidate)
        media_type = IMAGE_TYPES.get(resolved.suffix.lower())
        if media_type and not any(part.startswith(".") for part in resolved.relative_to(root).parts) and resolved.is_file():
            return resolved, media_type
    except (OSError, ValueError, RuntimeError):
        pass
    return None


def now() -> datetime:
    """Local, timezone-aware now. STUDY_NOW (ISO 8601) freezes the clock for tests."""
    fixed = os.environ.get("STUDY_NOW")
    if fixed:
        dt = datetime.fromisoformat(fixed)
        return dt if dt.tzinfo else dt.astimezone()
    return datetime.now().astimezone()


def now_iso() -> str:
    return now().isoformat(timespec="seconds")
