"""MCP stdio entry point. Each feature module exposes register(mcp) and owns its tools.

Never print to stdout here: stdout is the MCP transport. Log to stderr.
"""

from __future__ import annotations

import importlib
import logging
import os
import sys

from mcp.server.mcpserver import MCPServer

log = logging.getLogger("study_harness")

INSTRUCTIONS = """\
学习工具箱（back_to_basics）。所有课程状态都只能通过这些工具读写，不要直接编辑 .study/ 下的文件。
开始时先调用 course_get()；若提示找不到学习库，用 course_open(root=<当前工作目录>)。
学习库可有多门课程和支线，每个对话各自绑定一门：用 course_list() 查看，用 course_open(course=...) 切换。用 track_create 开始支线，用 track_update 增加站点或调整状态。
引用课本时只写印刷页码（cite:<材料id>/<印刷页>），PDF 页码与 Obsidian 链接由工具生成。
用 teaching_mode 查看或切换本课程的授课模式。用 math_keys_set 按课程内容设置书桌的公式快捷栏。
判题与矩阵计算用 math_check / math_compute，不要心算。
课程地图和学习首页会自动更新。
用 capture 存下随手记录或想留待以后再问的问题，可附上来源课程和单元。用 nodes / place 查看并归位碎片（见 capture skill）。
"""

# Feature modules, in registration order. Missing modules are skipped (useful while developing).
MODULES = [
    "course",       # vault_init, course_create, course_open, course_get, course_list, outline_save, progress_update
    "teaching",     # teaching_mode
    "mathkeys",     # math_keys_set
    "pages",        # source_ingest, source_set_labels, page_resolve, page_image
    "transcripts",  # page_text, transcript_save, transcript_status, text_search
    "lessons",      # lesson_save
    "attempts",     # attempt_record, attempts_pending
    "mathcheck",    # math_check, math_compute
    "notes",        # note_upsert, note_get, note_find, log_append
    "srs",          # srs_add, srs_due, srs_review
    "migrate",      # vault_upgrade
    "materialmap",  # material_map_get, material_map_save, outline_coverage
    "concepts",     # concept_status
    "tracks",       # track_create, track_update
    "nodes",        # capture, place, nodes
    "figure",  # figure_save
]


def build() -> MCPServer:
    mcp = MCPServer("study", instructions=INSTRUCTIONS)
    for name in MODULES:
        try:
            mod = importlib.import_module(f"study_harness.{name}")
        except ModuleNotFoundError as e:
            if e.name == f"study_harness.{name}":
                log.warning("module %s not present, skipping", name)
                continue
            raise
        mod.register(mcp)
    return mcp


def main() -> None:
    os.environ.setdefault("PYTHONUTF8", "1")
    for stream in (sys.stderr,):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except Exception:
            pass
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    build().run("stdio")


if __name__ == "__main__":
    main()
