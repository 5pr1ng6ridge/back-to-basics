"""Round-trip Obsidian notes, user-owned sections, maps and learning logs."""

from __future__ import annotations

import io
import logging
import re
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from ruamel.yaml import YAML

from . import context, labels, paths, store
from .context import Course, Study

log = logging.getLogger(__name__)

PROTECTED = {"我的理解", "我的解答"}
_KINDS = {"concept", "theorem", "definition", "method", "exercise", "connection", "extension", "application"}
_CONCEPT = ["一句话直觉", "形式定义", "最小例子与反例", "证明与推导", "用途", "我容易误解的点", "我的理解", "相关链接", "出处"]
_TEMPLATES = {
    "concept": _CONCEPT, "definition": _CONCEPT,
    "theorem": _CONCEPT,
    "method": ["适用场景", "步骤", "证明与推导", "用途", "易错点", "典型题", "我的理解", "相关链接", "出处"],
    "exercise": ["题目", "我的解答", "参考解", "证明与推导", "用途", "错因", "涉及概念", "出处"],
}
_CONNECTION = ["联系", "证明与推导", "用途", "历史", "延伸阅读", "我的理解", "出处"]
_CACHE: dict[Path, tuple[tuple[int, int], dict, str, list[tuple[str, str]]]] = {}
_FM = re.compile(r"\A(?:﻿)?---[^\S\r\n]*\r?\n(.*?)^---[^\S\r\n]*(?:\r?\n|$)", re.S | re.M)
_PLACEHOLDER = re.compile(r"%%.*?%%", re.S)


def _yaml() -> YAML:
    yaml = YAML(typ="rt")
    yaml.preserve_quotes = True
    yaml.allow_unicode = True
    return yaml


def _split_body(body: str) -> tuple[str, list[tuple[str, str]]]:
    """Keep complete raw heading/body spans, including their trailing whitespace."""
    starts: list[tuple[int, str]] = []
    offset = 0
    fence: tuple[str, int] | None = None
    for line in body.splitlines(keepends=True):
        mark = re.match(r"^ {0,3}(`{3,}|~{3,})(.*?)(?:\r?\n)?$", line)
        if mark:
            run, rest = mark.groups()
            if fence is None:
                fence = (run[0], len(run))
            elif run[0] == fence[0] and len(run) >= fence[1] and not rest.strip():
                fence = None
        elif fence is None:
            heading = re.match(r"^## ([^\r\n]*)(?:\r?\n|$)", line)
            if heading:
                starts.append((offset, heading[1].strip()))
        offset += len(line)
    if not starts:
        return body, []
    sections = [(name, body[start:(starts[i + 1][0] if i + 1 < len(starts) else len(body))])
                for i, (start, name) in enumerate(starts)]
    return body[:starts[0][0]], sections


def _content(raw: str) -> str:
    lines = raw.splitlines(keepends=True)
    return "".join(lines[1:])


def _filled(sections: list[tuple[str, str]]) -> bool:
    return any(_PLACEHOLDER.sub("", _content(raw)).strip() for name, raw in sections if name in PROTECTED)


def _parse(text: str) -> tuple[Any, str, list[tuple[str, str]]]:
    front = _FM.match(text)
    try:
        fields = _yaml().load(front[1]) if front else {}
    except Exception as exc:
        raise ToolError("笔记 YAML 头部无法读取；请先在 Obsidian 修复 frontmatter 后重试。") from exc
    if fields is None:
        fields = {}
    if not isinstance(fields, dict):
        raise ToolError("笔记 frontmatter 须为键值表；请先修复后重试。")
    preamble, sections = _split_body(text[front.end():] if front else text)
    return fields, preamble, sections


def _dump_frontmatter(fields) -> str:
    buffer = io.StringIO()
    _yaml().dump(fields, buffer)
    return buffer.getvalue()


def _replace_frontmatter(text: str, fields) -> str:
    """Replace the YAML payload and keep the delimiters and Markdown body verbatim."""
    match = _FM.match(text)
    if match is None:
        raise ToolError("找不到笔记的 YAML 头部。")
    front = _dump_frontmatter(fields)
    if text[:match.start(1)].endswith("\r\n"):
        front = front.replace("\n", "\r\n")
    return text[:match.start(1)] + front + text[match.end(1):]


def _folder(study: Study, key: str) -> Path:
    value = study.vault_config().get("folders", {}).get(key)
    if not isinstance(value, str) or not value:
        raise ToolError(f"vault.yaml 缺少 folders.{key}；请补齐目录映射后重试。")
    return _inside(study, value)


def _inside(study: Study, value: str) -> Path:
    result = (study.root / value).resolve()
    if not result.is_relative_to(study.root.resolve()):
        raise ToolError("配置路径超出学习库；请在 vault.yaml 中使用库内相对路径。")
    return result


def _read_note(path: Path):
    stat = path.stat()
    signature = (stat.st_mtime_ns, stat.st_size)
    cached = _CACHE.get(path)
    if cached and cached[0] == signature:
        return cached[1:]
    text = store.read_text(path)
    fields, preamble, sections = _parse(text)
    _CACHE[path] = (signature, fields, preamble, sections)
    return fields, preamble, sections


def _all_notes(study: Study):
    folders = sorted({_folder(study, kind) for kind in _KINDS} | {_inside(study, "知识笔记")}, key=str)
    seen = set()
    for folder in folders:
        if not folder.is_dir():
            continue
        for path in sorted(folder.rglob("*.md")):
            resolved = path.resolve()
            if resolved in seen or not resolved.is_relative_to(study.root.resolve()):
                continue
            seen.add(resolved)
            fields, preamble, sections = _read_note(path)
            if fields.get("id"):
                yield path, fields, preamble, sections


def _lookup(study: Study, id: str):
    matches = [entry for entry in _all_notes(study) if entry[1].get("id") == id]
    if not matches:
        raise ToolError(f"找不到笔记 {id!r}；请先用 note_upsert 创建。")
    if len(matches) > 1:
        raise ToolError(f"笔记 id {id!r} 重复；请在 Obsidian 修复重复 id 后重试。")
    return matches[0]


def get_note(study: Study, id: str) -> dict:
    """Read a note in an explicit vault (also used by vault-global SRS)."""
    path, _, _, _ = _lookup(study, id)
    # Read fields and digest from the same snapshot, including externally edited notes.
    text = store.read_text(path)
    fields, _, sections = _parse(text)
    return {"path": path.relative_to(study.root).as_posix(), "sha": store.sha256_text(text),
            "frontmatter": dict(fields), "sections": {name: _content(raw) for name, raw in sections},
            "protected_filled": _filled(sections)}


def note_get(id: str) -> dict:
    return get_note(context.get_study(), id)


def _section(name: str, content: str) -> str:
    if "\n" in name or "\r" in name or not name.strip():
        raise ToolError("段落标题须为单行非空文本；请只提供 ## 后面的标题。")
    raw = f"## {name}\n\n{content.rstrip()}\n\n"
    _, parsed = _split_body(raw + "## study-section-boundary\n")
    if [heading for heading, _ in parsed] != [name.strip(), "study-section-boundary"]:
        raise ToolError("段落正文含额外的 ## 标题或未闭合代码围栏；请拆成独立 sections 并闭合围栏后重试。")
    return raw


def _insert(sections: list[tuple[str, str]], name: str, raw: str, order: list[str]) -> None:
    index = len(sections)
    if name in order:
        rank = order.index(name)
        index = next((i for i, (key, _) in enumerate(sections) if key in order and order.index(key) > rank), index)
    # Appending a heading to a final user span without a newline would corrupt it.
    # Put the new span before that final section and keep the user span byte-exact.
    if index == len(sections) and sections and not sections[-1][1].endswith("\n"):
        index -= 1
    sections.insert(index, (name, raw))


def _resolve_cites(course: Course, cites: list[dict]) -> list[str]:
    links = []
    for cite in cites:
        try:
            sid, printed = cite["sid"], cite["printed"]
            link = labels.obsidian_link(course.material(sid), course.index(sid), printed)
        except (KeyError, TypeError, ValueError, ToolError) as exc:
            raise ToolError("引用无法解析；请确认 sid 已导入学习库、printed 是有效印刷页码后重试。") from exc
        if link not in links:
            links.append(link)
    return links


def note_upsert(kind: str, id: str, title: str, fields: dict | None = None,
                sections: dict[str, str] | None = None, cites: list[dict] | None = None,
                expected_sha: str | None = None, cites_mode: str = "merge") -> dict:
    study = context.get_study()
    with store.file_lock(study.study_dir / "note-index"):
        result, courses = _upsert(study, study.course(), kind, id, title, fields, sections, cites, expected_sha, cites_mode)
    return refresh_pages(result, study, courses, note_id=id)


def _upsert(study, course, kind, id, title, fields, sections, cites, expected_sha, cites_mode):
    if cites_mode not in {"merge", "replace"}:
        raise ToolError("cites_mode 须为 merge 或 replace。")
    if kind not in _KINDS or not isinstance(id, str) or not id.strip() or not isinstance(title, str) or not title.strip():
        raise ToolError("请提供有效 kind、非空 id 和标题。")
    fields, requested = fields or {}, dict(sections or {})
    if not isinstance(fields, dict) or any(not isinstance(v, str) for v in requested.values()):
        raise ToolError("fields 须为键值表，sections 须为标题到正文字符串的键值表。")
    warnings = []
    for name in list(requested):
        if name.strip() in PROTECTED:
            del requested[name]
            warnings.append(f"已忽略受保护段落「{name}」；请由学习者在 Obsidian 中填写。")
        elif "".join(name.split()).lower() == "ai审阅":
            del requested[name]
            warnings.append("审阅意见请在对话中反馈，需要留存时使用学习日志。")
    domain = fields.get("domain")
    if origin := fields.get("source_fragment"):
        from . import nodes
        source = nodes.graph(study).by_id.get(str(origin))
        if source is None or not source.is_fragment:
            raise ToolError("source_fragment 须为已有碎片的 id。")
        domain = domain or source.fields.get("domain")
        if not domain:
            raise ToolError("请为分支笔记提供 fields.domain。")
        fields = {**fields, "domain": domain}
        source_link = nodes._link_target(source)
    folder = _folder(study, kind)
    if domain is not None:
        parts = domain.split("/") if isinstance(domain, str) else []
        if not 1 <= len(parts) <= 2 or any(not p or paths.sanitize_filename(p) != p for p in parts):
            raise ToolError("domain 须为安全的学科目录，如 理学/数学。")
        folder = _inside(study, str(Path("知识笔记").joinpath(*parts)))
    links = _resolve_cites(course, cites) if cites is not None else None
    found = [entry for entry in _all_notes(study) if entry[1].get("id") == id]
    if len(found) > 1:
        raise ToolError("笔记 id 重复；请先修复重复 id。")
    path = found[0][0] if found else folder / (paths.sanitize_filename(title) + ".md")
    with store.file_lock(path):
        exists = path.is_file()
        text = store.read_text(path) if exists else ""
        if exists:
            front, preamble, chunks = _parse(text)
            if front.get("id") != id:
                raise ToolError("此标题对应的文件已被另一笔记占用；请换一个标题。")
            if front.get("kind") != kind:
                raise ToolError("已有笔记的 kind 不同；请使用原 kind 更新。")
        else:
            front = {"id": id, "kind": kind, "title": title, "aliases": [], "courses": [], "cites": [],
                     "status": "skeleton", "understanding": "empty", "understand": 0, "compute": 0, "prove": 0}
            if kind in {"concept", "theorem", "definition"}:
                front["prereqs"] = []
            elif kind in {"method", "exercise"}:
                front.update(uses=[], source_problem="", difficulty=1, answer_check="")
            else:
                front.update(links=[], origin="ai-suggested")
            preamble, chunks = f"\n# {title}\n\n", []
        if exists and path.is_relative_to(_inside(study, "知识笔记")):
            discipline = path.parent.relative_to(_inside(study, "知识笔记")).as_posix()
            if discipline != "." and domain and discipline != domain:
                fields = {**fields, "domain": discipline}
                warnings.append(f"已有笔记保留原学科 {discipline}。")
        if origin:
            previous = _content(dict(chunks).get("来源碎片", "")).strip()
            sources = list(dict.fromkeys([*previous.splitlines(), source_link]))
            requested["来源碎片"] = "\n".join(sources)
        current_sha = store.sha256_text(text)
        if expected_sha is not None and (not exists or expected_sha != current_sha):
            raise ToolError(f"笔记已变化；当前 sha={current_sha}。请先 note_get，再用当前 sha 合并更新。")
        previous = front.get("courses")
        previous_courses = [cid for cid in previous if isinstance(cid, str)] if isinstance(previous, list) else []
        for key, value in fields.items():
            if key in {"id", "kind", "title", "updated", "cites"}:
                warnings.append(f"已忽略 fields.{key}；请使用对应专用参数。")
                continue
            front[key] = value
        for key in ("understand", "compute", "prove"):
            front.setdefault(key, 0)
            if isinstance(front.get(key), bool) or not isinstance(front.get(key), int) or not 0 <= front[key] <= 5:
                raise ToolError(f"{key} 须为 0–5 的整数；请修正 fields 后重试。")
        front.setdefault("status", "skeleton")
        front.setdefault("understanding", "empty")
        if front.get("status") not in {"skeleton", "drafted", "understood", "mastered"}:
            raise ToolError("status 须为 skeleton/drafted/understood/mastered。")
        if front.get("understanding") not in {"empty", "submitted", "reviewed"}:
            raise ToolError("understanding 须为 empty/submitted/reviewed。")
        courses = front.get("courses") or []
        if not isinstance(courses, list) or any(not isinstance(c, str) for c in courses):
            raise ToolError("courses 须为课程 id 列表；请修正 fields 后重试。")
        if course.id not in courses:
            courses.append(course.id)
        front.update(title=title, courses=courses, updated=paths.now_iso())
        order = _TEMPLATES.get(kind, _CONNECTION)
        if not exists:
            for name in order:
                chunks.append((name, _section(name, "%% 用自己的话写…… %%" if name in PROTECTED else "")))
        if kind in {"concept", "definition", "theorem"}:
            order = list(order)
            order.insert(order.index("相关链接"), "记号与材料对照")
        if links is not None:
            old_links = front.get("cites") or []
            if not isinstance(old_links, list) or any(not isinstance(link, str) for link in old_links):
                raise ToolError("已有 cites 须为链接字符串列表；请修复笔记头部后重试。")
            resulting_links = list(dict.fromkeys([*old_links, *links])) if cites_mode == "merge" else links
            front["cites"] = resulting_links
            requested["出处"] = "\n".join(f"- {link}" for link in resulting_links)
        for name, content in requested.items():
            raw = _section(name, content)
            indices = [i for i, (key, _) in enumerate(chunks) if key == name]
            if indices:
                for index in indices:
                    chunks[index] = (name, raw)
            else:
                _insert(chunks, name, raw, order)
        if front.get("understanding") == "empty" and _filled(chunks):
            front["understanding"] = "submitted"
        result = "---\n" + _dump_frontmatter(front) + "---\n" + preamble + "".join(raw for _, raw in chunks)
        store.atomic_write_text(path, result)
        _CACHE.pop(path, None)
    return ({"path": path.relative_to(study.root).as_posix(), "sha": store.sha256_text(result),
             "created": not exists, "warnings": warnings}, [*previous_courses, *courses])


def note_find(query: str, kind: str | None = None, limit: int = 20) -> dict:
    if not isinstance(limit, int) or limit < 0:
        raise ToolError("limit 须为非负整数。")
    query = re.sub(r"\s+", "", query).casefold()
    matches = []
    for path, fields, preamble, chunks in _all_notes(context.get_study()):
        if kind is not None and fields.get("kind") != kind:
            continue
        aliases = fields.get("aliases") or []
        if isinstance(aliases, str):
            aliases = [aliases]
        headings = [fields.get("id", ""), fields.get("title", ""), *aliases]
        metadata = any(query in re.sub(r"\s+", "", str(value)).casefold() for value in headings)
        body = preamble + "".join(raw for _, raw in chunks)
        if metadata or query in re.sub(r"\s+", "", body).casefold():
            matches.append((0 if metadata else 1, {"id": fields["id"], "title": fields.get("title", path.stem),
                            "kind": fields.get("kind"), "path": path.relative_to(context.get_study().root).as_posix()}))
    matches.sort(key=lambda value: (value[0], value[1]["title"], value[1]["id"]))
    return {"matches": [match for _, match in matches[:limit]]}


def _outline_progress(course: Course):
    outline = store.read_yaml(course.outline_yaml, {}) or {}
    progress = store.read_json(course.progress_json, {}) or {}
    return outline.get("units", []), progress


def _auto_block(path: Path, name: str, content: str, heading: str) -> str:
    start, end = f"<!-- study:{name}:start -->", f"<!-- study:{name}:end -->"
    with store.file_lock(path):
        previous = store.read_text(path, heading + "\n\n")
        text = previous
        if text.count(start) != text.count(end) or text.count(start) > 1:
            raise ToolError(f"{path.name} 的自动区块标记不完整或重复；请修复 {start} / {end} 后重试。")
        block = start + "\n" + content.rstrip() + "\n" + end
        if start in text:
            first, last = text.index(start), text.index(end)
            if last < first:
                raise ToolError(f"{path.name} 的自动区块结束标记在开始之前；请调整顺序。")
            text = text[:first] + block + text[last + len(end):]
        else:
            text += ("" if text.endswith("\n\n") else "\n\n") + block + "\n"
        if text != previous:
            store.atomic_write_text(path, text)
    return text


def moc_regen(course: Course) -> dict:
    meta = store.read_yaml(course.course_yaml, {}) or {}
    title = meta.get("title", course.id)
    units, progress = _outline_progress(course)
    entries = list(_all_notes(course.study))
    by_id = {fields["id"]: fields.get("title", path.stem) for path, fields, _, _ in entries}
    chapters: dict[str, list[dict]] = defaultdict(list)
    for unit in units:
        chapters[unit.get("chapter") or "课程单元"].append(unit)
    from .viewer_http import viewer_url
    lines = [f"[打开课程阅读器]({viewer_url(course)})", "", "## 学习单元", ""]
    for chapter, chapter_units in chapters.items():
        lines.extend([f"### {chapter}", ""])
        for unit in chapter_units:
            state = progress.get("units", {}).get(unit["id"], {}).get("state", "locked")
            marker = " ▶" if state == "active" else " 🔒" if state == "locked" else ""
            lines.append(f"- [{'x' if state == 'done' else ' '}] {unit['id']} {unit['title']}{marker}")
            for concept in unit.get("concepts", []):
                lines.append(f"  - [[{by_id[concept]}]]" if concept in by_id else f"  - {concept}（未建）")
        lines.append("")
    lines.extend(["## 课程笔记", ""])
    grouped: dict[str, list[str]] = defaultdict(list)
    for path, fields, _, _ in entries:
        if course.id in (fields.get("courses") or []):
            grouped[path.parent.relative_to(course.study.root).as_posix()].append(fields.get("title", path.stem))
    for folder, titles in sorted(grouped.items()):
        lines.extend([f"### {folder}", "", *[f"- [[{t}]]" for t in sorted(titles)], ""])
    path = _folder(course.study, "course") / paths.sanitize_filename(title) / "MOC.md"
    text = _auto_block(path, "moc", "\n".join(lines), f"# {title} 课程地图")
    return {"path": path.relative_to(course.study.root).as_posix(), "sha": store.sha256_text(text)}


def home_update(study: Study) -> dict:
    from .course import course_summaries
    from .viewer_http import viewer_url
    summaries = course_summaries(study)
    from . import nodes
    library = nodes.all_nodes(study)
    recent = sorted((node for node in library if node.is_fragment),
                    key=lambda node: (str(node.fields.get("captured") or ""), node.id), reverse=True)
    lines = ["## 从碎片出发", ""]
    branches = defaultdict(list)
    for node in library:
        if origin := node.fields.get("source_fragment"):
            branches[str(origin)].append(node)
    for seed in recent[:5]:
        linked = "、".join(nodes._link_target(note) for note in branches[seed.id])
        lines.append(f"- {nodes._link_target(seed)}" + (f" → {linked}" if linked else ""))
    if not recent:
        lines.append("在书桌随手贴一段想法，或在学习对话中说「记一下」。")
    lines.extend(["", "## 当前主线", ""])
    regular = [entry for entry in summaries if entry["kind"] == "course"]
    if not regular:
        lines.append("尚无课程")
    for entry in regular:
        course = Course(study, entry["id"])
        bookmark = entry["bookmark"] or {}
        unit_id = bookmark.get("unit")
        lines.extend([f"### {entry['title']}", "",
                      f"- 进度：{entry['units_done']}/{entry['units_total']}"])
        if bookmark:
            lines.extend([f"- 上次停在：{unit_id} · {bookmark.get('anchor', '')} · {bookmark.get('step', '')}",
                          f"- 笔记：{bookmark.get('note', '')}", f"- 时间：{bookmark.get('at', '')}"])
        else:
            lines.append("- 尚无书签")
        course_dir = _folder(study, "course") / paths.sanitize_filename(entry["title"])
        moc = course_dir / "MOC.md"
        if moc.is_file():
            target = moc.relative_to(study.root).with_suffix("").as_posix()
            lines.append(f"- [[{target}|课程地图]]")
        lines.append(f"- [继续]({viewer_url(course, unit_id)})")
        ready = entry["next_ready"]
        lines.append(f"- 下一步：{ready['id']} {ready['title']}" if ready else "- 下一步：暂无就绪单元")
        lines.append("")
    tracks = [entry for entry in summaries if entry["kind"] == "track" and entry["status"] in {"active", "paused"}]
    if tracks:
        lines.extend(["## 支线", ""])
        for entry in sorted(tracks, key=lambda entry: entry["status"]):
            course = Course(study, entry["id"])
            title = entry["title"]
            moc = _folder(study, "course") / paths.sanitize_filename(title) / "MOC"
            target = moc.relative_to(study.root).as_posix()
            line = f"- [[{target}|{title}]] · {entry['units_done']}/{entry['units_total']} 站"
            origin = entry["origin"]
            if origin and origin["type"] == "fragment" and origin["title"] is not None:
                line += f" · 起点 [[{origin['title']}]]"
            if entry["status"] == "paused":
                line += " · 已搁置"
            unit_id = (entry["bookmark"] or {}).get("unit")
            lines.append(f"{line} · [继续]({viewer_url(course, unit_id)})")
    lines.extend(["", "## 今日复习", ""])
    try:
        from . import srs
    except ImportError:
        lines.append("复习模块尚未安装")
    else:
        lines.append(f"待复习：{srs.due_count(study)} 张卡片")
        seen = set()
        for card in srs.due(study, 5):
            if card["note"] not in seen:
                lines.append(f"- [[{card['title']}]]")
                seen.add(card["note"])
    path = _inside(study, study.vault_config().get("home", "00-home.md"))
    text = _auto_block(path, "home", "\n".join(lines), "# 学习首页")
    return {"path": path.relative_to(study.root).as_posix(), "sha": store.sha256_text(text)}


def refresh_pages(result: dict, study: Study, course_ids: Iterable[str] = (), *,
                  note_id: str | None = None, all_courses: bool = False) -> dict:
    """Best-effort refresh after the tool has committed its own changes."""
    def warn(exc: Exception) -> None:
        log.exception("课程地图/首页没能自动更新")
        result.setdefault("warnings", []).append(f"课程地图/首页没能自动更新：{exc}")

    try:
        # Serialize reading source state and publishing pages across MCP processes.
        with store.file_lock(study.study_dir / "auto-pages"):
            try:
                requested = set(course_ids)
                for cid in study.course_ids() if requested or note_id is not None or all_courses else ():
                    course = Course(study, cid)
                    try:
                        if all_courses or cid in requested or (
                            note_id is not None and any(note_id in unit.get("concepts", [])
                                                       for unit in (course.outline() or {}).get("units", []))
                        ):
                            moc_regen(course)
                    except Exception as exc:
                        warn(exc)
            except Exception as exc:
                warn(exc)
            try:
                home_update(study)
            except Exception as exc:
                warn(exc)
    except Exception as exc:
        warn(exc)
    return result


def log_append(markdown: str, unit: str | None = None) -> dict:
    study, course = context.get_study(), context.get_course()
    clock = paths.now()
    title = (store.read_yaml(course.course_yaml, {}) or {}).get("title", course.id)
    suffix = ""
    if unit:
        units, _ = _outline_progress(course)
        found = next((entry for entry in units if entry["id"] == unit), None)
        if found is None:
            raise ToolError("找不到此单元；请用 outline_get 确认 unit id 后重试。")
        suffix = f" · {unit} {found['title']}"
    date = clock.strftime("%Y-%m-%d")
    path = _folder(study, "log") / f"{date}.md"
    with store.file_lock(path):
        text = store.read_text(path, f"# {date} 学习日志\n\n")
        if not text.endswith("\n\n"):
            text += "\n\n"
        text += f"## {clock:%H:%M} · {title}{suffix}\n\n{markdown.rstrip()}\n\n"
        store.atomic_write_text(path, text)
    return {"path": path.relative_to(study.root).as_posix(), "sha": store.sha256_text(text)}


def register(mcp: MCPServer) -> None:
    @mcp.tool(name="note_upsert")
    def upsert_tool(kind: str, id: str, title: str, fields: dict | None = None,
                    sections: dict[str, str] | None = None, cites: list[dict] | None = None,
                    expected_sha: str | None = None, cites_mode: str = "merge") -> dict:
        """创建或合并笔记。fields.domain 按学科归档，如 理学/数学；fields.source_fragment 继承来源碎片的学科并创建双链。sections 可写「证明与推导」「用途」。cites 使用库内 sid/printed，cites_mode 为 merge（默认并集）或 replace；受保护段落由学习者填写，expected_sha 校验并发。"""
        return note_upsert(kind, id, title, fields, sections, cites, expected_sha, cites_mode)

    @mcp.tool(name="note_get")
    def get_tool(id: str) -> dict:
        """按 frontmatter id 获取笔记内容、sha 及受保护段落填写状态。"""
        return note_get(id)

    @mcp.tool(name="note_find")
    def find_tool(query: str, kind: str | None = None, limit: int = 20) -> dict:
        """按 id、标题、别名及正文查找笔记；忽略大小写和空白，kind 可筛选种类。"""
        return note_find(query, kind, limit)

    @mcp.tool(name="log_append")
    def log_tool(markdown: str, unit: str | None = None) -> dict:
        """将 Markdown 追加到今日学习日志；unit 可指定当前课程单元。"""
        return log_append(markdown, unit)
