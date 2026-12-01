"""Which vault and which course a tool call operates on, plus every state-file path.

Resolution order for the vault root: course_open(root) > $STUDY_ROOT > walk up
from the process cwd looking for a .study/ directory.

Current course: explicit argument > this process's course_open choice > .study/state.json
{"last": id} (written by the last course_open in any session) > the only regular course.
Each MCP process (= one chat session) keeps its own current course, so two sessions can
study different courses in the same vault without switching each other.

Materials live in the vault-level library .study/library/<sid>/ and can be shared by
several courses. Vaults created before layout 2 keep them under .study/<course>/materials/;
paths fall back to that location until vault_upgrade moves them.
"""

from __future__ import annotations

import os
import threading
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from . import store
from .paths import STUDY_DIRNAME, find_root, posix, to_native

EXPLORE_ID = "explore"
RESERVED_IDS = {"library", EXPLORE_ID}

_lock = threading.Lock()
_current_root: Path | None = None
_current_course: str | None = None
_home_checked_root: Path | None = None


@dataclass(frozen=True)
class Study:
    root: Path

    @property
    def study_dir(self) -> Path:
        return self.root / STUDY_DIRNAME

    @property
    def state_json(self) -> Path:
        return self.study_dir / "state.json"

    @property
    def vault_yaml(self) -> Path:
        """Folder mapping for notes; written by vault_init from templates."""
        return self.study_dir / "vault.yaml"

    @property
    def srs_json(self) -> Path:
        return self.study_dir / "srs.json"

    @property
    def srs_log(self) -> Path:
        return self.study_dir / "srs-log.jsonl"

    @property
    def library_dir(self) -> Path:
        return self.study_dir / "library"

    # --- library (vault-level materials) -------------------------------------------

    def _legacy_material_dir(self, sid: str) -> Path | None:
        for cid in self.course_ids():
            candidate = self.study_dir / cid / "materials" / sid
            if (candidate / "index.json").is_file():
                return candidate
        return None

    def material_dir(self, sid: str) -> Path:
        target = self.library_dir / sid
        if (target / "index.json").is_file():
            return target
        return self._legacy_material_dir(sid) or target

    def index_json(self, sid: str) -> Path:
        return self.material_dir(sid) / "index.json"

    def text_dir(self, sid: str) -> Path:
        """Vision transcripts: p0098.md (zero-padded PDF index)."""
        return self.material_dir(sid) / "text"

    def ocr_dir(self, sid: str) -> Path:
        """Original PDF text layer, extracted once at ingest: p0098.txt."""
        return self.material_dir(sid) / "ocr"

    def cache_dir(self, sid: str) -> Path:
        """Rendered page images: p0098.png."""
        return self.material_dir(sid) / "cache"

    def map_yaml(self, sid: str) -> Path:
        """Section → concept map written by material_map_save."""
        return self.material_dir(sid) / "map.yaml"

    def material_ids(self) -> list[str]:
        ids = set()
        if self.library_dir.is_dir():
            ids.update(d.name for d in self.library_dir.iterdir() if (d / "index.json").is_file())
        for cid in self.course_ids():
            legacy = self.study_dir / cid / "materials"
            if legacy.is_dir():
                ids.update(d.name for d in legacy.iterdir() if (d / "index.json").is_file())
        return sorted(ids)

    def index(self, sid: str) -> dict[str, Any]:
        data = store.read_json(self.index_json(sid))
        if data is None:
            raise ToolError(f"材料 {sid!r} 还没有导入学习库（source_ingest）。")
        return data

    def material(self, sid: str) -> dict[str, Any]:
        """Library metadata {id, type, title, short, pdf}; works for materials of any course."""
        index = self.index(sid)
        found = None
        for cid in self.course_ids():
            meta = store.read_yaml(self.study_dir / cid / "course.yaml", {}) or {}
            found = next((m for m in meta.get("materials", []) if m.get("id") == sid), None)
            if found:
                break
        found = dict(found or {})
        found.setdefault("id", sid)
        found.setdefault("type", "pdf")
        found["title"] = index.get("title") or found.get("title") or sid
        found["short"] = index.get("short") or found.get("short") or sid
        found["pdf"] = index.get("pdf") or found.get("pdf")
        return found

    def material_courses(self, sid: str) -> list[str]:
        result = []
        for cid in self.course_ids():
            meta = store.read_yaml(self.study_dir / cid / "course.yaml", {}) or {}
            if any(m.get("id") == sid for m in meta.get("materials", [])):
                result.append(cid)
        return result

    def layout(self) -> int:
        """2 when materials are in the vault-level library (or the vault has none yet)."""
        for cid in self.course_ids():
            legacy = self.study_dir / cid / "materials"
            if legacy.is_dir() and any((d / "index.json").is_file() for d in legacy.iterdir()):
                return 1
        return 2

    # --- courses -------------------------------------------------------------------

    def course_ids(self) -> list[str]:
        if not self.study_dir.is_dir():
            return []
        return sorted(d.name for d in self.study_dir.iterdir()
                      if d.is_dir() and d.name != "library" and (d / "course.yaml").is_file())

    def regular_course_ids(self) -> list[str]:
        return [cid for cid in self.course_ids() if Course(self, cid).kind == "course"]

    def last_id(self) -> str | None:
        """The course chosen most recently by any session (state.json)."""
        st = store.read_json(self.state_json, {}) or {}
        ids = self.course_ids()
        for key in ("last", "active"):
            if st.get(key) in ids:
                return st[key]
        regular = self.regular_course_ids()
        return regular[0] if len(regular) == 1 else None

    def active_id(self) -> str | None:
        """This process's current course, else the last one chosen in any session."""
        with _lock:
            current = _current_course if _current_root == self.root else None
        if current in self.course_ids():
            return current
        return self.last_id()

    def set_active(self, cid: str) -> None:
        """Pin cid for this process and remember it as the last course for hooks and new sessions."""
        global _current_course, _current_root
        with _lock:
            if _current_root is None:
                _current_root = self.root
            if _current_root == self.root:
                _current_course = cid
        with store.file_lock(self.state_json):
            st = store.read_json(self.state_json, {}) or {}
            st.pop("active", None)
            st["last"] = cid
            store.write_json(self.state_json, st)

    def course(self, cid: str | None = None) -> "Course":
        cid = cid or self.active_id()
        if not cid:
            ids = self.course_ids()
            if not ids:
                raise ToolError("学习库里还没有课程：先用 course_create 创建。")
            raise ToolError(f"有多门课程 {ids}，请用 course_open(course=...) 选择本次对话的课程，或在参数里指定 course。")
        if cid not in self.course_ids():
            raise ToolError(f"找不到课程 {cid!r}；现有课程：{self.course_ids()}")
        return Course(self, cid)

    def vault_config(self) -> dict[str, Any]:
        return store.read_yaml(self.vault_yaml, {}) or {}

    def viewer_host(self) -> str:
        """Bind host for the viewer HTTP server: vault.yaml viewer.host, else 127.0.0.1."""
        host = (self.vault_config().get("viewer") or {}).get("host")
        if isinstance(host, str) and host.strip():
            return host.strip()
        return "127.0.0.1"

    def viewer_port(self) -> int:
        """One viewer per vault: vault.yaml viewer.port, else a port derived from the vault path."""
        port = (self.vault_config().get("viewer") or {}).get("port")
        if port:
            return int(port)
        return 4500 + zlib.crc32(posix(self.root).lower().encode("utf-8")) % 400


@dataclass(frozen=True)
class Course:
    study: Study
    id: str

    @property
    def dir(self) -> Path:
        return self.study.study_dir / self.id

    @property
    def course_yaml(self) -> Path:
        return self.dir / "course.yaml"

    @property
    def outline_yaml(self) -> Path:
        return self.dir / "outline.yaml"

    @property
    def progress_json(self) -> Path:
        return self.dir / "progress.json"

    @property
    def attempts_jsonl(self) -> Path:
        return self.dir / "attempts.jsonl"

    @property
    def sessions_jsonl(self) -> Path:
        return self.dir / "sessions.jsonl"

    @property
    def lessons_dir(self) -> Path:
        return self.dir / "lessons"

    def lesson_md(self, unit: str) -> Path:
        return self.lessons_dir / f"{unit}.md"

    def lesson_keys(self, unit: str) -> Path:
        return self.lessons_dir / f"{unit}.keys.json"

    # Material paths delegate to the vault-level library.
    def material_dir(self, sid: str) -> Path:
        return self.study.material_dir(sid)

    def index_json(self, sid: str) -> Path:
        return self.study.index_json(sid)

    def text_dir(self, sid: str) -> Path:
        return self.study.text_dir(sid)

    def ocr_dir(self, sid: str) -> Path:
        return self.study.ocr_dir(sid)

    def cache_dir(self, sid: str) -> Path:
        return self.study.cache_dir(sid)

    def meta(self) -> dict[str, Any]:
        data = store.read_yaml(self.course_yaml)
        if data is None:
            raise ToolError(f"缺少 {self.course_yaml}")
        return data

    @property
    def kind(self) -> str:
        return (store.read_yaml(self.course_yaml, {}) or {}).get("kind", "course")

    @property
    def is_track(self) -> bool:
        return self.kind == "track"

    @property
    def is_explore(self) -> bool:
        return self.kind == "explore"

    def outline(self) -> dict[str, Any] | None:
        return store.read_yaml(self.outline_yaml)

    def progress(self) -> dict[str, Any]:
        return store.read_json(self.progress_json) or {"v": 1, "bookmark": None, "units": {}}

    def index(self, sid: str) -> dict[str, Any]:
        return self.study.index(sid)

    def material(self, sid: str) -> dict[str, Any]:
        """Library metadata of sid. Any library material is readable from any course;
        use attached(sid) to check whether it is one of this course's own materials."""
        return self.study.material(sid)

    def attached(self, sid: str) -> bool:
        return any(m.get("id") == sid for m in self.meta().get("materials", []))

    def viewer_host(self) -> str:
        return self.study.viewer_host()

    def viewer_port(self) -> int:
        return self.study.viewer_port()


def default_port(course_id: str) -> int:
    """Port used by layout-1 vaults (one viewer per course); vault_upgrade pins it in vault.yaml."""
    return 4500 + zlib.crc32(course_id.encode("utf-8")) % 400


def open_root(root: str | os.PathLike[str]) -> Study:
    """Pin the vault root for this process (course_open)."""
    global _current_root, _current_course
    p = to_native(root).resolve()
    if not p.is_dir():
        raise ToolError(f"目录不存在：{p}")
    with _lock:
        if _current_root != p:
            _current_course = None
        _current_root = p
    return Study(p)


def get_study() -> Study:
    with _lock:
        if _current_root is not None:
            return Study(_current_root)
    env = os.environ.get("STUDY_ROOT")
    if env:
        return Study(to_native(env).resolve())
    found = find_root(Path.cwd())
    if found:
        return Study(found)
    raise ToolError("未找到学习库（没有 .study/ 目录）。请先调用 course_open(root=<学习库路径>)，新库用 vault_init。")


def get_course(course: str | None = None) -> Course:
    return get_study().course(course)


def claim_initial_home_refresh(study: Study, *, opened: bool = False) -> bool:
    """Refresh once at startup and when course_open switches vaults."""
    global _home_checked_root
    with _lock:
        if _home_checked_root is None or (opened and study.root != _home_checked_root):
            _home_checked_root = study.root
            return True
        return False


def reset_for_tests() -> None:
    global _current_root, _current_course, _home_checked_root
    with _lock:
        _current_root = None
        _current_course = None
        _home_checked_root = None
