"""Claude Code / Codex / Memoh 命令 hook：轻量读取学习状态，所有故障均静默放行。

Claude Code 和 Codex 的 hook 输入输出格式相同；差别只在编辑工具：Claude Code 用 Write/Edit（file_path），
Codex 用 apply_patch（tool_input.command 是补丁正文，也可能经 Bash 调用）。Memoh 自带 agent 的协议
另成一套，见 handle_memoh。
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from . import paths, store, teaching, vault_sync

_EDIT_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
_START_LIMIT = 9999
_TEACHING_HEADING = "教学守则（学习者在书桌「设置」里维护；与更早出现的版本不同时以这一份为准）："
_TEACHING_CUT = "可调用 teaching_mode() 查看完整教学守则。"
_PATCH_TARGET = re.compile(r"^\*\*\* (?:(?:Add|Update|Delete) File|Move to): (.+?)\s*$", re.M)


def _context(event: str, text: str) -> dict:
    return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}


def _targets(data: dict) -> list[str]:
    name, tool_input = data.get("tool_name"), data.get("tool_input") or {}
    if name in _EDIT_TOOLS and isinstance(tool_input, dict):
        value = tool_input.get("file_path") or tool_input.get("notebook_path")
        return [value] if isinstance(value, str) else []
    if name in {"apply_patch", "Bash"}:
        command = tool_input.get("command") or tool_input.get("input") if isinstance(tool_input, dict) else tool_input
        if isinstance(command, list):
            command = "\n".join(map(str, command))
        if isinstance(command, str) and (name == "apply_patch" or "*** Begin Patch" in command):
            return _PATCH_TARGET.findall(command)
    return []


def _guard(study, data: dict) -> dict | None:
    cwd = paths.to_native(data.get("cwd") or os.getcwd())
    for value in _targets(data):
        target = paths.to_native(value)
        if not target.is_absolute():
            target = cwd / target
        if target.resolve().is_relative_to(study.study_dir.resolve()):
            return {"hookSpecificOutput": {
                "hookEventName": "PreToolUse", "permissionDecision": "deny",
                "permissionDecisionReason": "禁止直接编辑 .study/ 状态，请使用 MCP 工具 lesson_save、outline_save、transcript_save、note_upsert 等。",
            }}
    return None


def _sync_notices(study, repeat: bool = False) -> list[str]:
    try:
        return vault_sync.take_notices(study.root, repeat=repeat)
    except (OSError, TimeoutError, ValueError):
        return []


def _due(study) -> int:
    cards = (store.read_json(study.srs_json, {}) or {}).get("cards", {})
    count = 0
    for card in cards.values():
        value = (card.get("fsrs") or {}).get("due")
        if value:
            try:
                due = datetime.fromisoformat(value)
                if due.tzinfo is None:
                    due = due.replace(tzinfo=paths.now().tzinfo)
                count += due <= paths.now()
            except (ValueError, TypeError):
                continue
    return count


def _courses(study) -> list[dict]:
    # Deliberately avoid context/course/attempts: hooks do not load the MCP SDK.
    result = []
    for directory in sorted(study.study_dir.iterdir()):
        if directory.name == "library" or not (directory / "course.yaml").is_file():
            continue
        meta = store.read_yaml(directory / "course.yaml", {}) or {}
        result.append({"id": directory.name, "dir": directory, "meta": meta,
                       "progress": store.read_json(directory / "progress.json", {}) or {},
                       "units": (store.read_yaml(directory / "outline.yaml", {}) or {}).get("units", []),
                       "pending": [row for row in store.read_jsonl(directory / "attempts.jsonl") if not row.get("seen", True)]})
    return result


def _last(study, courses) -> str | None:
    state = store.read_json(study.study_dir / "state.json", {}) or {}
    ids = [course["id"] for course in courses]
    for key in ("last", "active"):
        if state.get(key) in ids:
            return state[key]
    regular = [course["id"] for course in courses if course["meta"].get("kind", "course") == "course"]
    return regular[0] if len(regular) == 1 else None


def _brief(value, limit=120) -> str:
    return str(value or "").replace("\r", " ").replace("\n", " ")[:limit]


def _study(root: Path) -> SimpleNamespace:
    return SimpleNamespace(root=root, study_dir=root / ".study", srs_json=root / ".study" / "srs.json")


_FRONT = re.compile(r"\A(?:\ufeff)?---[^\S\r\n]*\r?\n(.*?)^---[^\S\r\n]*(?:\r?\n|$)", re.S | re.M)
_RAW_HEAD = re.compile(r"^## 原文[^\S\r\n]*\r?\n\s*", re.M)
_RAW_FENCED = re.compile(r"(`{3,})capture\r?\n(.*?)\r?\n\1[^\S\r\n]*(?:\r?\n|\Z)", re.S)
_NEXT_HEADING = re.compile(r"^## ", re.M)


def _seeds(study) -> list[dict]:
    """待归位碎片（frontmatter 没有 placed）。只读文件头，不加载 nodes/mcp；出错时当作没有。"""
    try:
        config = store.read_yaml(study.study_dir / "vault.yaml", {}) or {}
        folder = (config.get("folders") or {}).get("fragment") or "05-碎片"
        directory = (study.root / folder).resolve()
        if not directory.is_relative_to(study.root.resolve()) or not directory.is_dir():
            return []
        rows = []
        for path in sorted(directory.glob("*.md")):
            text = store.read_text(path, "")
            front = _FRONT.match(text)
            try:
                fields = store.loads_yaml(front[1]) if front else None
            except Exception:
                continue  # 头部坏掉的文件跳过，不影响其他碎片
            if not isinstance(fields, dict) or fields.get("kind") != "fragment" or not fields.get("id") or fields.get("placed"):
                continue
            body, head = "", _RAW_HEAD.search(text, front.end())
            if head:
                fenced = _RAW_FENCED.match(text, head.end())  # 含标题或围栏的原文被包在 capture 围栏里
                if fenced:
                    body = fenced[2]
                else:
                    end = _NEXT_HEADING.search(text, head.end())
                    body = text[head.end():end.start() if end else len(text)]
            rows.append({"id": str(fields["id"]), "captured": str(fields.get("captured") or ""),
                         "preview": _brief(body.strip(), 80)})
        rows.sort(key=lambda row: (row["captured"], row["id"]))
        return rows
    except Exception:
        return []


def _seed_notice(study) -> list[str]:
    seeds = _seeds(study)
    if not seeds:
        return []
    lines = [f"有 {len(seeds)} 条待归位碎片（学习者在书桌随手存下的）。在不打断当前步骤的时机，按 capture 流程调用 nodes 和 place "
             "归位，再用一两句话告诉学习者每条连到了哪里。最早的几条："]
    lines += [json.dumps({"id": row["id"], "preview": row["preview"]}, ensure_ascii=False) for row in seeds[:5]]
    return ["\n".join(lines)]


def _status(study, courses: list[dict]) -> list[str]:
    """每门课的书签与待办；会话开始的提示和 Memoh 每轮的状态共用。"""
    parts = [] if courses else ["学习库尚无课程；可用 course_create 创建。"]
    for course in courses:
        meta, units = course["meta"], course["units"]
        title = _brief(meta.get("title"), 80)
        if meta.get("kind") == "track":
            states = course["progress"].get("units", {})
            done = sum(states.get(unit["id"], {}).get("state") == "done" for unit in units)
            text = f"支线「{title}」：{done}/{len(units)} 站"
        else:
            text = f"课程 {course['id']}（{title}）"
        text += f"；未读阅读器作答：{len(course['pending'])}。"
        bookmark = course["progress"].get("bookmark")
        if bookmark:
            unit = bookmark.get("unit", "")
            title = next((u.get("title", "") for u in units if u.get("id") == unit), "")
            text += (f" 书签：{_brief(unit)} {_brief(title, 80)}；标题={_brief(bookmark.get('anchor'))}；"
                     f"阶段={_brief(bookmark.get('step'), 40)}；备注={_brief(bookmark.get('note'))}；时间={_brief(bookmark.get('at'), 40)}。")
        else:
            text += " 尚无学习书签。"
        parts.append(text)
    parts.append(f"到期复习卡片：{_due(study)}；待归位碎片：{len(_seeds(study))}。")
    return parts


def _pending(courses: list[dict], notices: list[str]) -> str | None:
    """阅读器未读作答的截断预览，加上同步提示；都没有时返回 None。"""
    pending = [course for course in courses if course["pending"]]
    if not pending:
        return "\n".join(notices) or None
    instructions = "；".join(f"attempts_pending(course={json.dumps(course['id'], ensure_ascii=False)})" for course in pending)
    lines = [f"阅读器有未读作答，以下仅为最多 10 条截断预览，尚未标记已读。请先调用 {instructions} 取回各课程全部完整作答，再结合课件在聊天中反馈："]
    rows = [(course["id"], row) for course in pending for row in course["pending"]]
    rows.sort(key=lambda pair: pair[1].get("at", ""), reverse=True)
    for cid, row in rows[:10]:
        answer = row.get("answer")
        answer = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
        compact = {"course": cid, "item": row.get("item"), "kind": row.get("kind"), "answer": answer[:120],
                   "verdict": row.get("verdict"), "detail": str(row.get("detail") or "")[:240]}
        lines.append(json.dumps(compact, ensure_ascii=False))
    return "\n".join([*lines, *notices])


def _teaching_prompt(root: Path) -> str:
    try:
        return teaching.main_prompt(root)
    except (OSError, ValueError):
        return ""


def _whole_lines(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:max(0, text.rfind("\n", 0, limit + 1))]


def _session_start_text(root: Path, status: str, source: str | None = None) -> str:
    if len(status) > _START_LIMIT:
        notice = "其余课程状态可用 course_list() 查看。"
        status = _whole_lines(status, _START_LIMIT - len(notice) - 1) + "\n" + notice
    # 侧边栏随消息附上守则；只有对话中途被压缩时，那一份可能已经丢了。
    prompt = "" if os.environ.get("STUDY_DESK_CHAT") == "1" and source != "compact" else _teaching_prompt(root)
    if not prompt:
        return status
    budget = _START_LIMIT - len(status) - 2
    if len(_TEACHING_HEADING) + 1 + len(prompt) <= budget:
        return f"{_TEACHING_HEADING}\n{prompt}\n\n{status}"
    if len(_TEACHING_HEADING) + len(_TEACHING_CUT) + 1 <= budget:
        excerpt = _whole_lines(prompt, budget - len(_TEACHING_HEADING) - len(_TEACHING_CUT) - 2)
        return "\n".join(filter(None, (_TEACHING_HEADING, excerpt, _TEACHING_CUT))) + "\n\n" + status
    return f"{_TEACHING_CUT}\n\n{status}" if len(_TEACHING_CUT) <= budget else status


def handle(event: str, data: dict) -> dict | None:
    """处理 hook 输入；返回 stdout JSON 或 None，不启动服务器和重型模块。"""
    root = paths.find_root(paths.to_native(data.get("cwd") or os.getcwd()))
    if root is None:
        return None
    study = _study(root)
    if event == "guard":
        return _guard(study, data)
    if event not in {"session-start", "prompt-submit", "session-end"}:
        return None
    courses = _courses(study)
    last = _last(study, courses)
    if event == "session-start":
        parts = [f"上次使用课程：{last or '无'}。",
                 "请先向学习者确认本次对话继续哪门课程，并调用 course_open(course=...) 选择，再用 course_get() 读取状态后教学。",
                 *_status(study, courses), *_sync_notices(study, repeat=True)]
        return _context("SessionStart", _session_start_text(root, "\n".join(parts), data.get("source")))
    if event == "prompt-submit":
        text = _pending(courses, [*_seed_notice(study), *_sync_notices(study)])
        return _context("UserPromptSubmit", text) if text else None
    if event == "session-end" and last:
        sessions = study.study_dir / last / "sessions.jsonl"
        row = {"at": paths.now_iso(), "event": "end", "session_id": data.get("session_id"), "reason": data.get("reason")}
        with store.file_lock(sessions, timeout=0.3):
            store.rewrite_jsonl(sessions, [*store.read_jsonl(sessions), row])
    return None


# ---------------------------------------------------------------- Memoh 自带 agent
# 协议不同：事件名在 $MEMOH_HOOK_EVENT，输出 decision / reason / append_context /
# append_system_section。每轮的 hook（BeforePromptBuild、UserMessageReceived、TurnEnd）
# 只带 session_id、不带会话的工作目录，所以会话第一次调用 study_* 工具后记下
# “会话 → 学习库”，之后的回合才注入守则和学习状态。学习库列表来自 $STUDY_VAULTS。

_MEMOH_NOTES = """你在 Memoh 自带 agent 里担任这个学习库的导师，下面是学习库的 AGENTS.md（导师守则），必须遵守。本环境的差异：
- study MCP 的工具名带前缀 study_（如 study_course_open）。教学流程在 skills 里，用 use_skill 加载：teach、practice、notes、review、wrap、outline、track、transcribe、course-init。
- study_page_image 返回的图像不会交给你：不要用 inline，拿到 path 后用 read 打开图片。
- 学习库通过 git 自动同步，不要自己运行 git。
- 本 Bot 的对话共用一个 study MCP 进程，course_open 对所有对话同时生效；同一时间只在一个对话里上课。"""


def _memoh_vaults() -> list[Path]:
    raw = os.environ.get("STUDY_VAULTS") or os.environ.get("STUDY_ROOT") or ""
    vaults = []
    for value in raw.split(os.pathsep):
        if value.strip():
            root = paths.to_native(value).resolve()
            if (root / ".study").is_dir() and root not in vaults:
                vaults.append(root)
    return vaults


def _memoh_sessions() -> Path:
    state = os.environ.get("STUDY_MEMOH_STATE") or Path.home() / ".local" / "state" / "study-memoh"
    return Path(state) / "sessions.json"


def _memoh_vault(session: str, vaults: list[Path]) -> Path | None:
    value = (store.read_json(_memoh_sessions(), {}) or {}).get(session)
    root = Path(value) if value else None
    return root if root in vaults else None


def _memoh_remember(session: str, root: Path) -> None:
    path = _memoh_sessions()
    with store.file_lock(path, timeout=2):
        data = store.read_json(path, {}) or {}
        if data.get(session) != str(root):
            data.pop(session, None)
            data[session] = str(root)
            store.write_json(path, dict(list(data.items())[-200:]))


def _memoh_targets(data: dict) -> list[Path]:
    """BeforeFileWrite / BeforeWorkspaceCommand 涉及的文件，换成绝对路径的候选。"""
    extra = data.get("extra") or {}
    values = [extra.get("path")] + [f.get("path") for f in extra.get("files") or [] if isinstance(f, dict)]
    command = extra.get("command")
    if isinstance(command, str) and "*** Begin Patch" in command:
        values += _PATCH_TARGET.findall(command)
    # Memoh 去掉了工作区根目录（hook 的 cwd，/data）前缀；相对路径也可能相对会话的工作目录。
    bases = [Path.cwd()] + [paths.to_native(v) for v in ((data.get("workspace") or {}).get("cwd"), extra.get("work_dir"))
                            if isinstance(v, str) and v.strip()]
    result = []
    for value in values:
        if isinstance(value, str) and value.strip():
            target = paths.to_native(value)
            result += [target] if target.is_absolute() else [base / target for base in bases]
    return result


def handle_memoh(event: str, data: dict) -> dict | None:
    vaults = _memoh_vaults()
    session = str(data.get("session_id") or "")
    if not vaults:
        return None
    if event == "PreToolUse" and (data.get("tool") or {}).get("name") == "apply_patch":
        # BeforeFileWrite lists only the source of a move. Inspect the raw patch
        # before execution so its Move to destination is protected as well.
        tool_input = (data.get("tool") or {}).get("input") or {}
        patch = tool_input.get("patch", "") if isinstance(tool_input, dict) else ""
        bases = [Path.cwd(), *vaults]
        for value in _PATCH_TARGET.findall(patch):
            target = paths.to_native(value)
            for base in bases:
                candidate = target if target.is_absolute() else base / target
                root = paths.find_root(candidate.parent)
                if root and candidate.resolve().is_relative_to((root / ".study").resolve()):
                    return {"decision": "deny", "reason": "禁止直接编辑 .study/ 状态，请使用 study_ 工具：study_lesson_save 等。"}
        return None
    if event in {"BeforeFileWrite", "BeforeWorkspaceCommand"}:
        for target in _memoh_targets(data):
            root = paths.find_root(target.parent)
            if root and target.resolve().is_relative_to((root / ".study").resolve()):
                return {"decision": "deny", "reason": "禁止直接编辑 .study/ 状态，请使用 study_ 工具："
                        "study_lesson_save、study_outline_save、study_transcript_save、study_note_upsert 等。"}
        return None
    if not session:
        return None
    if event in {"PreToolUse", "PostToolUse"}:  # MCP 调用不经过 Memoh 的 PreToolUse，只有 PostToolUse
        if str((data.get("tool") or {}).get("name") or "").startswith("study_") and not _memoh_vault(session, vaults):
            _memoh_remember(session, vaults[0])  # 本 Bot 的 study MCP 指向第一个登记的学习库
        return None
    root = _memoh_vault(session, vaults)
    if event == "BeforePromptBuild":
        if root is None:
            listed = "、".join(str(v) for v in vaults)
            return {"append_system_section": [{"id": "study-pointer", "retention": "optional", "cache": "stable", "text":
                    f"如果本对话的工作目录是学习库 {listed}（或其子目录），你是这个学习库的导师：先用 read 读它的 AGENTS.md"
                    "（导师守则）并遵守，调用 study_course_list 了解各门课进度，再向学习者确认本次继续哪门课"
                    "（study_course_open）。教学流程在 skills 里（use_skill 加载 teach 等）。工作目录不是学习库时忽略本段。"}]}
        study = _study(root)
        rules = store.read_text(root / "AGENTS.md", "")
        prompt = _teaching_prompt(root)
        rules = "\n\n".join(part for part in (_MEMOH_NOTES, rules.strip(), f"{_TEACHING_HEADING}\n{prompt}" if prompt else "") if part)
        status = "学习状态（每轮更新）：\n" + "\n".join(_status(study, _courses(study)))
        return {"append_system_section": [
            {"id": "study-rules", "retention": "preferred", "cache": "stable", "text": rules},
            {"id": "study-status", "retention": "preferred", "cache": "dynamic", "text": status},
        ]}
    if root is None:
        return None
    if event == "UserMessageReceived":
        study = _study(root)
        text = _pending(_courses(study), [*_seed_notice(study), *_sync_notices(study)])
        return {"append_context": text} if text else None
    if event == "TurnEnd":
        vault_sync.request(root)
    return None


def main() -> None:
    """study-hook <session-start|prompt-submit|guard|session-end|memoh>；异常静默，始终成功退出。"""
    try:
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
        event = sys.argv[1] if len(sys.argv) > 1 else ""
        raw = sys.stdin.buffer.read().decode("utf-8") if hasattr(sys.stdin, "buffer") else sys.stdin.read()
        data = json.loads(raw)
        if event == "memoh":
            result = handle_memoh(data.get("event") or os.environ.get("MEMOH_HOOK_EVENT", ""), data)
        else:
            result = handle(event, data)
        if result is not None:
            sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
    except BaseException:
        pass


if __name__ == "__main__":
    main()
