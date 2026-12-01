"""节点与碎片：现有笔记加上随手存下的碎片，连成一张图（契约见 docs/NODES.md）。

纯函数（读取、建图、详情、碎片列表、hints）供 MCP 工具、书桌 HTTP 和测试共用；register 只做 MCP 包装。
"""

from __future__ import annotations

import difflib
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import context, labels, lint, notes, paths, store
from .context import Study

FRAGMENT_DIR = "05-碎片"
DOMAINS = ("哲学", "经济学", "法学", "教育学", "文学", "历史学", "理学", "工学", "农学", "医学",
           "军事学", "管理学", "艺术学", "交叉学科")
SOURCES = {"desk", "chat"}
STATUSES = {"seed", "placed", "sprout"}
MAX_TEXT = 20000
MAX_LINKS = 5
RAW, DRAFT, QUESTION, RELATED = "原文", "理解（草稿）", "想一想", "相关"
_ORDER = [RAW, DRAFT, QUESTION, RELATED]
_CONCEPT_KINDS = {"concept", "theorem", "definition"}
_WIKILINK = re.compile(r"(!?)\[\[([^\[\]\n]+?)\]\]")
_FILE_EXT = re.compile(r"\.(?:pdf|png|jpe?g|gif|svg|webp|bmp|mp[34]|webm|wav|m4a|epub|canvas|base)$", re.I)
_UNSAFE_RAW = re.compile(r"^(?:## |\s{0,3}(?:`{3,}|~{3,}))", re.M)
_RAW_FENCE = re.compile(r"\A(`{3,})capture\n(.*)\n\1\Z", re.S)
_COMMENT = re.compile(r"%%.*?%%", re.S)


@dataclass
class Node:
    id: str
    kind: str
    path: Path
    fields: Any
    preamble: str
    sections: list[tuple[str, str]]
    title: str = ""
    aliases: list[str] = field(default_factory=list)

    @property
    def is_fragment(self) -> bool:
        return self.kind == "fragment"


# ---------------------------------------------------------------- 读取

def fragment_dir(study: Study) -> Path:
    value = (study.vault_config().get("folders") or {}).get("fragment") or FRAGMENT_DIR
    if not isinstance(value, str):
        raise ToolError("vault.yaml 的 folders.fragment 须为库内相对路径。")
    return notes._inside(study, value)


def _section(sections: list[tuple[str, str]], name: str) -> str | None:
    for key, raw in sections:
        if key == name:
            return notes._content(raw)
    return None


def _text(sections, name: str) -> str:
    return (_section(sections, name) or "").strip()


def raw_text(sections) -> str:
    body = _section(sections, RAW) or ""
    body = body.strip("\n")
    fenced = _RAW_FENCE.match(body)
    return fenced[2] if fenced else body.strip()


def _clip(text: str, limit: int) -> str:
    flat = re.sub(r"\s+", " ", _COMMENT.sub("", text or "")).strip()
    return flat if len(flat) <= limit else flat[:limit].rstrip() + "…"


def _aliases(fields) -> list[str]:
    value = fields.get("aliases") or []
    if isinstance(value, str):
        value = [value]
    return [str(item) for item in value if str(item).strip()] if isinstance(value, list) else []


def _make(path: Path, fields, preamble, sections) -> Node:
    node = Node(id=str(fields["id"]), kind=str(fields.get("kind") or ""), path=path, fields=fields,
                preamble=preamble, sections=sections, aliases=_aliases(fields))
    title = str(fields.get("title") or "").strip()
    if not title and node.is_fragment:
        title = _clip(raw_text(sections), 20) or node.id
    node.title = title or path.stem
    return node


def _fragments(study: Study) -> list[Node]:
    folder = fragment_dir(study)
    if not folder.is_dir():
        return []
    result = []
    for path in sorted(folder.glob("*.md")):
        try:
            fields, preamble, sections = notes._read_note(path)
        except Exception:
            continue  # 头部坏掉的文件不阻断其他节点
        if fields.get("id") and fields.get("kind") == "fragment":
            result.append(_make(path, fields, preamble, sections))
    return result


def all_nodes(study: Study) -> list[Node]:
    """所有节点；id 重复时保留先发现的那个。"""
    seen_paths, seen_ids, result = set(), set(), []
    entries = [_make(*entry) for entry in notes._all_notes(study)] + _fragments(study)
    for node in entries:
        resolved = node.path.resolve()
        if resolved in seen_paths or node.id in seen_ids:
            continue
        seen_paths.add(resolved)
        seen_ids.add(node.id)
        result.append(node)
    return result


def status(node: Node) -> str | None:
    if not node.is_fragment:
        return None
    if not node.fields.get("placed"):
        return "seed"
    draft = _text(node.sections, DRAFT)
    return "placed" if draft_sha(draft) == node.fields.get("draft_sha") else "sprout"


def summary(node: Node) -> str:
    if node.is_fragment:
        return _clip(_text(node.sections, DRAFT) or raw_text(node.sections), 80)
    if node.kind in _CONCEPT_KINDS:
        return _clip(_text(node.sections, "一句话直觉"), 80)
    for _, raw in node.sections:
        text = _clip(notes._content(raw), 80)
        if text:
            return text
    return ""


# ---------------------------------------------------------------- 图

def _norm(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().casefold()


class Graph:
    def __init__(self, nodes: list[Node], root: Path):
        self.root = root
        self.nodes = nodes
        self.by_id = {node.id: node for node in nodes}
        self._paths = {_norm(node.path.relative_to(root).with_suffix("").as_posix()): node for node in nodes}
        self._titles: dict[str, Node] = {}
        self._aliases: dict[str, Node] = {}
        self._stems: dict[str, Node] = {}
        for node in nodes:
            self._titles.setdefault(_norm(node.title), node)
            for alias in node.aliases:
                self._aliases.setdefault(_norm(alias), node)
            self._stems.setdefault(_norm(node.path.stem), node)
        self._out: dict[str, list[dict]] = {}

    def resolve(self, name: str) -> Node | None:
        key = _norm(name)
        return self._titles.get(key) or self._aliases.get(key) or self._stems.get(key)

    def wikilink(self, inner: str) -> tuple[str, Node | None, bool]:
        """返回 (显示文字, 解析到的节点, 是否为文件链接)。"""
        target, _, display = inner.partition("|")
        target = target.strip()
        name, _, heading = target.partition("#")
        name = name.strip()
        last = name.replace("\\", "/").rsplit("/", 1)[-1]
        if last.lower().endswith(".md"):
            last = last[:-3]
        shown = display.strip() or (f"{last} > {heading.strip()}" if heading.strip() and last else last or heading.strip())
        path = name.replace("\\", "/").removesuffix(".md")
        node = self._paths.get(_norm(path)) or (self.resolve(last) if last else None)
        if node is None and last and name.lower() != last.lower():
            node = self.resolve(name)
        is_file = node is None and bool(_FILE_EXT.search(last) or ".pdf" in target.lower())
        return shown, node, is_file

    def _body(self, node: Node) -> str:
        return _COMMENT.sub("", node.preamble + "".join(raw for _, raw in node.sections))

    def out(self, node: Node) -> list[dict]:
        """有向边，按契约顺序：碎片 links → 正文双链 → prereqs/uses；同一目标合并。"""
        if node.id in self._out:
            return self._out[node.id]
        edges: list[dict] = []
        index: dict[str, dict] = {}
        missing: set[str] = set()

        def add(target: Node | None, why: str | None = None, title: str | None = None):
            if target is None:
                if title and _norm(title) not in missing:
                    missing.add(_norm(title))
                    edges.append({"title": title, "missing": True})
                return
            if target.id == node.id:
                return
            if target.id in index:
                if why and not index[target.id].get("why"):
                    index[target.id]["why"] = why
                return
            edge = {"id": target.id, "title": target.title, "kind": target.kind}
            if why:
                edge["why"] = why
            index[target.id] = edge
            edges.append(edge)

        if origin := node.fields.get("source_fragment"):
            add(self.by_id.get(str(origin)), "这篇笔记记录了从该碎片延伸出的结论。")
        if node.is_fragment:
            for link in node.fields.get("links") or []:
                if isinstance(link, dict) and link.get("id"):
                    target = self.by_id.get(str(link["id"]))
                    add(target, str(link.get("why") or "").strip() or None, None if target else str(link["id"]))
        for match in _WIKILINK.finditer(self._body(node)):
            shown, target, is_file = self.wikilink(match[2])
            if target is not None:
                add(target)
            elif not is_file:
                add(None, title=shown)
        for key in ("prereqs", "uses"):
            values = node.fields.get(key) or []
            for value in values if isinstance(values, list) else []:
                value = str(value).strip()
                if value:
                    target = self.by_id.get(value) or self.resolve(value)
                    add(target, title=value)
        self._out[node.id] = edges
        return edges

    def incoming(self, node: Node) -> list[dict]:
        result = []
        for other in self.nodes:
            if other.id == node.id:
                continue
            edge = next((e for e in self.out(other) if e.get("id") == node.id), None)
            if edge is not None:
                item = {"id": other.id, "title": other.title, "kind": other.kind}
                if edge.get("why"):
                    item["why"] = edge["why"]
                result.append(item)
        return sorted(result, key=lambda item: (item["title"], item["id"]))


def graph(study: Study) -> Graph:
    return Graph(all_nodes(study), study.root)


def belongs_to_unit(node: Node, unit: dict, course_id: str) -> bool:
    if node.id in (unit.get("concepts") or []):
        return True
    # Legacy outlines can omit concept ids. Match note titles or aliases in this course's unit title.
    return course_id in (node.fields.get("courses") or []) and any(
        len(name) >= 2 and _norm(name) in _norm(unit.get("title", "")) for name in [node.title, *node.aliases])


def network(study: Study) -> dict:
    g = graph(study)
    courses = {}
    outlines = {}
    ranges = {}
    indices = {}
    for cid in study.course_ids():
        course = study.course(cid)
        if course.is_explore:
            continue
        courses[cid] = course.meta().get("title") or cid
        outlines[cid] = (course.outline() or {}).get("units", [])
        ranges[cid] = []
        for number, unit in enumerate(outlines[cid]):
            pages = unit.get("pages") or {}
            sid = pages.get("sid")
            if not sid:
                continue
            if sid not in indices:
                indices[sid] = store.read_json(study.index_json(sid), {}) or {}
            index = indices[sid]
            if index.get("pdf"):
                try:
                    lo, hi = labels.resolve_range(index, pages)
                except (KeyError, TypeError, ValueError):
                    continue
                ranges[cid].append((Path(index["pdf"]).name, lo, hi, number))

    def describe(n: Node) -> dict:
        enrolled = [cid for cid in (n.fields.get("courses") or []) if cid in courses]
        cites = [(match[1], int(match[2])) for cite in n.fields.get("cites") or []
                 if (match := re.search(r"\[\[(?:[^|#]*/)?([^/|#]+\.pdf)#page=(\d+)", str(cite), re.I))]
        tracks = set(enrolled)
        units = []
        for cid in courses:
            named = [i for i, unit in enumerate(outlines[cid]) if belongs_to_unit(n, unit, cid)]
            cited = [i for filename, lo, hi, i in ranges[cid]
                     if any(name == filename and lo <= page <= hi for name, page in cites)]
            if named or cited:
                tracks.add(cid)
                units.extend(named or cited)
        requires = []
        for key in ("prereqs", "uses"):
            for value in n.fields.get(key) or []:
                target = g.by_id.get(str(value)) or g.resolve(str(value))
                if target and target.id != n.id:
                    requires.append(target.id)
        return {"id": n.id, "title": n.title, "kind": n.kind, "aliases": n.aliases,
                "domain": n.fields.get("domain") or "未分类", "summary": summary(n),
                "captured": str(n.fields.get("captured") or ""), "courses": sorted(tracks),
                "unitOrder": min(units) if units else None, "requires": sorted(set(requires))}

    return {"courses": courses, "nodes": [describe(n) for n in g.nodes],
            "edges": [{"source": n.id, "target": e["id"], "why": e.get("why", "")}
                      for n in g.nodes for e in g.out(n) if "id" in e]}


def _escape_link_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")


def _image_embed(root: Path, inner: str) -> str | None:
    target, _, alt = inner.partition("|")
    target, alt = target.strip(), alt.strip()
    candidate = Path(target)
    if (candidate.anchor or "\\" in target or any(part.startswith(".") for part in target.split("/"))
            or candidate.suffix.lower() not in paths.IMAGE_TYPES):
        return None
    relative = target
    if paths.vault_image(root, relative) is None:
        matches = []
        for folder, dirs, files in os.walk(root):
            dirs[:] = [name for name in dirs if not name.startswith(".")]
            if candidate.name in files:
                match = (Path(folder) / candidate.name).relative_to(root).as_posix()
                if paths.vault_image(root, match) is not None:
                    matches.append(match)
        if not matches:
            return None
        relative = min(matches, key=lambda path: (len(path), path))
    shown = candidate.stem if not alt or alt.isdecimal() else alt
    return f"![{_escape_link_text(shown)}](/api/vault-file/{quote(relative)})"


def note_markdown(g: Graph, node: Node, materials: dict[str, str] | None = None) -> str:
    """把笔记里的双链和图片嵌入转换成书桌 Markdown。"""
    lines = node.preamble.splitlines(keepends=True)
    for i, line in enumerate(lines):
        if line.strip():
            if line.startswith("# "):
                del lines[i]
            break
    filled = (raw for _, raw in node.sections if _COMMENT.sub("", notes._content(raw)).strip())
    body = "".join(lines) + "".join(filled)

    def replace(match: re.Match) -> str:
        if match[1] and (embed := _image_embed(g.root, match[2])) is not None:
            return embed
        shown, target, _ = g.wikilink(match[2])
        if target is not None:
            return f"[{_escape_link_text(shown)}](node:{quote(target.id, safe='')})"
        pdf = re.fullmatch(r"(?:.*/)?([^/]+\.pdf)#page=([1-9]\d*)", match[2].partition("|")[0], re.I)
        if pdf and materials and (sid := materials.get(pdf[1])):
            return f"[{_escape_link_text(shown)}](/api/page/{quote(sid, safe='')}/{pdf[2]}.png)"
        return shown

    parts, prose = [], []
    start = 0
    for fence in lint._fences(body):
        # Comments opened before a fence can hide it. Markers inside a fence are literal.
        while (opening := body.find("%%", start, fence.start)) != -1:
            closing = body.find("%%", opening + 2)
            if closing == -1:
                break
            prose.append(body[start:opening])
            start = closing + 2
        if fence.start < start:
            continue
        prose.append(body[start:fence.start])
        text = _WIKILINK.sub(replace, "".join(prose))
        parts.extend((text if parts else text.lstrip(), body[fence.start:fence.end]))
        prose.clear()
        start = fence.end
    prose.append(_COMMENT.sub("", body[start:]))
    tail = _WIKILINK.sub(replace, "".join(prose))
    markdown = "".join(parts) + tail.rstrip() if parts else tail.strip()
    return markdown if markdown.endswith("\n") else markdown + "\n"


def node_detail(study: Study, id: str) -> dict:
    g = graph(study)
    node = g.by_id.get(id)
    if node is None:
        raise KeyError(id)
    data = {"id": node.id, "kind": node.kind, "title": node.title, "aliases": node.aliases,
            "path": node.path.relative_to(study.root).as_posix(), "vault": study.root.name,
            "status": status(node), "domain": node.fields.get("domain") or None, "captured": None, "fragment": None, "md": "",
            "links_out": g.out(node), "links_in": g.incoming(node)}
    if node.is_fragment:
        from .course import course_summaries, unit_reference

        origin = node.fields.get("from")
        data["from"] = None
        if isinstance(origin, dict) and isinstance(origin.get("course"), str) and origin["course"]:
            data["from"] = unit_reference(study, origin["course"], origin.get("unit"))
        branch_keys = ("id", "title", "status", "units_done", "units_total")
        data["branches"] = [{key: row[key] for key in branch_keys} for row in course_summaries(study)
                            if (row.get("origin") or {}).get("type") == "fragment" and row["origin"]["id"] == id]
        data.update(captured=str(node.fields.get("captured") or "") or None,
                    fragment={"raw": raw_text(node.sections), "draft": _text(node.sections, DRAFT),
                              "question": _text(node.sections, QUESTION)})
    else:
        materials = {Path(study.material(sid).get("pdf") or "").name: sid for sid in study.material_ids()}
        data["md"] = note_markdown(g, node, materials)
        data["lessons"] = []
        for cid in study.course_ids():
            course = study.course(cid)
            for unit in (course.outline() or {}).get("units", []):
                if belongs_to_unit(node, unit, cid) and course.lesson_md(unit["id"]).is_file():
                    data["lessons"].append({"course": cid, "unit": unit["id"], "title": unit["title"]})
    return data


def fragment_list(study: Study, limit: int = 20) -> dict:
    fragments = _fragments(study)
    fragments.sort(key=lambda node: (str(node.fields.get("captured") or ""), node.id), reverse=True)
    rows = [{"id": node.id, "title": node.title, "status": status(node), "domain": node.fields.get("domain") or None,
             "captured": str(node.fields.get("captured") or "") or None, "preview": _clip(raw_text(node.sections), 80)}
            for node in fragments]
    return {"fragments": rows[:limit], "pending": sum(row["status"] == "seed" for row in rows)}


def hints(study: Study, text: str, exclude: str | None = None, limit: int = 5) -> list[dict]:
    """原文里字面出现的已有节点标题或别名；不调用模型。"""
    haystack = _norm(text)
    found: dict[str, tuple[int, dict]] = {}
    for node in all_nodes(study):
        if node.id == exclude or (node.is_fragment and not node.fields.get("placed")):
            continue
        for name in [node.title, *node.aliases]:
            key = _norm(name)
            if len(key) >= 2 and key in haystack:
                best = found.get(node.id)
                if best is None or len(key) > best[0]:
                    found[node.id] = (len(key), {"id": node.id, "title": node.title})
    ranked = sorted(found.values(), key=lambda pair: (-pair[0], pair[1]["title"]))
    return [item for _, item in ranked[:limit]]


# ---------------------------------------------------------------- 写入

def _dump(front, preamble: str, chunks: list[tuple[str, str]]) -> str:
    return "---\n" + notes._dump_frontmatter(front) + "---\n" + preamble + "".join(raw for _, raw in chunks)


def _raw_block(text: str) -> str:
    """原文逐字保存；含二级标题或代码围栏时包进 capture 围栏，免得打乱分段。"""
    if not _UNSAFE_RAW.search(text):
        return text
    longest = max((len(run) for run in re.findall(r"`{3,}", text)), default=2)
    fence = "`" * max(3, longest + 1)
    return f"{fence}capture\n{text}\n{fence}"


def _next_id(study: Study, folder: Path) -> str:
    prefix = f"f-{paths.now():%Y%m%d}-"
    numbers = []
    for node in _fragments(study):
        if node.id.startswith(prefix) and node.id[len(prefix):].isdigit():
            numbers.append(int(node.id[len(prefix):]))
    for path in folder.glob(prefix + "*.md"):
        rest = path.stem[len(prefix):]
        if rest.isdigit():
            numbers.append(int(rest))
    return prefix + str(max(numbers, default=0) + 1)


def _lock(study: Study):
    return store.file_lock(study.study_dir / "fragments")


def capture_fragment(study: Study, text: str, source: str = "chat", *,
                     origin: dict | None = None, legacy_question: str | None = None) -> dict:
    if not isinstance(text, str) or not text.strip():
        raise ToolError("text 须为非空文本。")
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(text) > MAX_TEXT and legacy_question is None:
        raise ToolError(f"文本超过 {MAX_TEXT} 字符；请分成几条再存。")
    if source not in SOURCES:
        raise ToolError("source 须为 chat 或 desk。")
    folder = fragment_dir(study)
    folder.mkdir(parents=True, exist_ok=True)
    with _lock(study):
        if legacy_question is not None:
            for node in _fragments(study):
                if node.fields.get("legacy_question") == legacy_question:
                    return {"id": node.id, "path": node.path.relative_to(study.root).as_posix(), "status": status(node)}
        id = _next_id(study, folder)
        path = folder / f"{id}.md"
        at = paths.now_iso()
        front: dict[str, Any] = {"id": id, "kind": "fragment", "title": "", "source": source,
                                 "captured": at, "updated": at}
        if origin is not None:
            front["from"] = origin
        if legacy_question is not None:
            front["legacy_question"] = legacy_question  # A retry can find a fragment saved before archiving.
        result = _dump(front, f"\n# {_clip(text, 20)}\n\n", [(RAW, f"## {RAW}\n\n{_raw_block(text)}\n\n")])
        store.atomic_write_text(path, result)
        notes._CACHE.pop(path, None)
    return {"id": id, "path": path.relative_to(study.root).as_posix(), "status": "seed"}


def _closest(g: Graph, value: str) -> str:
    labels = {f"{node.title}（{node.id}）": node for node in g.nodes}
    names = difflib.get_close_matches(value, [*labels, *g.by_id], n=3, cutoff=0.3)
    shown = []
    for name in names:
        node = labels.get(name) or g.by_id.get(name)
        label = f"{node.title}（{node.id}）"
        if label not in shown:
            shown.append(label)
    return "；最接近的有：" + "、".join(shown) if shown else "；请先用 nodes(query=…) 查 id"


def _link_target(node: Node) -> str:
    stem = node.path.stem
    return f"[[{node.title}]]" if stem == node.title else f"[[{stem}|{node.title}]]"


def _target_name(g: Graph, folder: Path, title: str, id: str, current: Path) -> Path:
    """首次归位后的文件名；与库里任何节点的文件名重复时加上 id，免得 Obsidian 双链指错。"""
    base = paths.sanitize_filename(title)
    taken = {_norm(node.path.stem) for node in g.nodes if node.path != current}
    for stem in (base, f"{base} ({id})"):
        candidate = folder / f"{stem}.md"
        if candidate == current or (_norm(stem) not in taken and not candidate.exists()):
            return candidate
    return current


def _put(chunks: list[tuple[str, str]], name: str, content: str) -> list[tuple[str, str]]:
    """写入或替换一段；正文含额外的 ## 标题或未闭合围栏时 notes._section 会拒绝。"""
    raw = notes._section(name, content)
    if _section(chunks, name) is None:
        notes._insert(chunks, name, raw, _ORDER)
        return chunks
    return [(key, raw if key == name else old) for key, old in chunks]


def draft_sha(text: str) -> str:
    return store.sha256_text(text.replace("\r\n", "\n").strip())


def _one_line(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def place_fragment(study: Study, id: str, title: str, domain: str, links: list[dict] | None,
                   draft: str, question: str) -> dict:
    for name, value in (("title", title), ("domain", domain), ("draft", draft), ("question", question)):
        if not isinstance(value, str) or not value.strip():
            raise ToolError(f"{name} 须为非空文本。")
    title, domain = _one_line(title), _one_line(domain)
    draft, question = draft.replace("\r\n", "\n").strip(), question.replace("\r\n", "\n").strip()
    parts = [part.strip() for part in domain.split("/")]
    if len(parts) > 2 or not all(parts) or parts[0] not in DOMAINS:
        raise ToolError("domain 须为「门类」或「门类/一级学科」，门类取：" + "、".join(DOMAINS) + "。")
    domain = "/".join(parts)
    links = [] if links is None else links
    if not isinstance(links, list) or len(links) > MAX_LINKS:
        raise ToolError(f"links 须为列表，最多 {MAX_LINKS} 条。")
    with _lock(study):
        g = graph(study)
        node = g.by_id.get(id)
        if node is None or not node.is_fragment:
            raise ToolError(f"找不到碎片 {id!r}；用 nodes(status=\"seed\") 查看待归位碎片。")
        clean, seen = [], set()
        for link in links:
            if not isinstance(link, dict) or not isinstance(link.get("id"), str) or not isinstance(link.get("why"), str):
                raise ToolError("links 的每一项须为 {id, why}。")
            target_id, why = link["id"].strip(), _one_line(link["why"])
            if target_id == id:
                raise ToolError("碎片不能连到自己。")
            if target_id not in g.by_id:
                raise ToolError(f"未知节点 id {target_id!r}" + _closest(g, target_id) + "。")
            if not why:
                raise ToolError(f"连到 {target_id!r} 的 why 不能为空：用一句话说清为什么相关。")
            if target_id in seen:
                raise ToolError(f"links 里 {target_id!r} 重复。")
            seen.add(target_id)
            clean.append({"id": target_id, "why": why})
        front, _, chunks = notes._parse(store.read_text(node.path))
        warnings = []
        if status(node) == "sprout":
            warnings.append("学习者已改过理解草稿，这次保留学习者的文字，没有写入新的 draft。")
        else:
            chunks = _put(chunks, DRAFT, draft)
            front["draft_sha"] = draft_sha(draft)
        chunks = _put(chunks, QUESTION, question)
        related = "".join(f"- {_link_target(g.by_id[link['id']])}：{link['why']}\n" for link in clean)
        chunks = _put(chunks, RELATED, related or "（暂无）")
        at = paths.now_iso()
        first = not front.get("placed")
        front.update(title=title, domain=domain, links=clean)
        if first:
            front["placed"] = at
        front["updated"] = at
        clash = [other for other in g.nodes if other.id != id and _norm(other.title) == _norm(title)]
        if clash:
            warnings.append(f"已有同名节点「{clash[0].title}」（{clash[0].id}）；可以换个更具体的标题。")
        text = _dump(front, f"\n# {title}\n\n", chunks)
        target = _target_name(g, node.path.parent, title, id, node.path) if first and not g.incoming(node) else node.path
        store.atomic_write_text(target, text)
        if target != node.path:
            node.path.unlink(missing_ok=True)
        notes._CACHE.pop(node.path, None)
        notes._CACHE.pop(target, None)
    placed = _make(target, *notes._read_note(target))
    return {"id": id, "path": target.relative_to(study.root).as_posix(), "status": status(placed), "warnings": warnings}


def list_nodes(study: Study, query: str | None = None, status_filter: str | None = None, limit: int = 200) -> dict:
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
        raise ToolError("limit 须为非负整数。")
    if status_filter is not None and status_filter not in STATUSES:
        raise ToolError("status 须为 seed、placed 或 sprout。")
    needle = re.sub(r"\s+", "", query).casefold() if query else ""
    ranked = []
    for node in all_nodes(study):
        state = status(node)
        if status_filter is not None and state != status_filter:
            continue
        rank = 0
        if needle:
            heads = [node.id, node.title, *node.aliases]
            body = node.preamble + "".join(raw for _, raw in node.sections)
            if any(needle in re.sub(r"\s+", "", h).casefold() for h in heads):
                rank = 0
            elif needle in re.sub(r"\s+", "", body).casefold():
                rank = 1
            else:
                continue
        item = {"id": node.id, "kind": node.kind, "title": node.title, "aliases": node.aliases, "summary": summary(node)}
        if node.is_fragment:
            item.update(domain=node.fields.get("domain") or None, status=state)
        ranked.append((rank, item))
    ranked.sort(key=lambda pair: (pair[0], pair[1]["title"], pair[1]["id"]))
    return {"nodes": [item for _, item in ranked[:limit]], "domains": list(DOMAINS)}


def _url(study: Study, id: str) -> str | None:
    try:
        from . import viewer_http
        return viewer_http.node_url(study, id)
    except Exception:
        return None  # 书桌地址只是附带信息，失败不影响保存


# ---------------------------------------------------------------- MCP

def capture(text: str, source: str = "chat", course: str | None = None, unit: str | None = None) -> dict:
    """存一条碎片或想留待以后再问的问题，可记录来源课程和单元。"""
    study = context.get_study()
    origin = None
    if course is not None or unit is not None:
        if course is not None and not course:
            raise ToolError("course 须为已有课程的 id。")
        selected = study.course(course)
        origin = {"course": selected.id}
        if unit is not None:
            from .course import find_unit
            find_unit(selected, unit)
            origin["unit"] = unit
    result = capture_fragment(study, text, source, origin=origin)
    return notes.refresh_pages({**result, "url": _url(study, result["id"])}, study)


def place(id: str, title: str, domain: str, links: list[dict] | None, draft: str, question: str) -> dict:
    study = context.get_study()
    result = place_fragment(study, id, title, domain, links, draft, question)
    return notes.refresh_pages({**result, "url": _url(study, id)}, study)


def nodes(query: str | None = None, status: str | None = None, limit: int = 200) -> dict:
    return list_nodes(context.get_study(), query, status, limit)


def register(mcp: MCPServer) -> None:
    @mcp.tool(name="capture")
    def capture_tool(text: str, source: str = "chat", course: str | None = None, unit: str | None = None) -> dict:
        """存一条碎片或想留待以后再问的问题。text 为原文，source 为 chat 或 desk；course/unit 可记录来源，仅给 unit 时使用当前课程。之后用 nodes 找相关节点、place 归位。"""
        return capture(text, source, course, unit)

    @mcp.tool(name="place")
    def place_tool(id: str, title: str, domain: str, links: list[dict], draft: str, question: str) -> dict:
        """归位碎片 id：简短 title；domain 为「门类」或「门类/一级学科」（14 门类见 nodes 返回的 domains）；links 为 0–5 条 {id, why}，why 一句话说清为什么相关；draft 为 2–4 句理解草稿（学习者改过后不会被覆盖）；question 为一个引人多想一步的问题。"""
        return place(id, title, domain, links, draft, question)

    @mcp.tool(name="nodes")
    def nodes_tool(query: str | None = None, status: str | None = None, limit: int = 200) -> dict:
        """列出节点（笔记与碎片）的紧凑索引：id、kind、标题、别名、一句话摘要；碎片另有 domain 和 status（seed 待归位 / placed / sprout 学习者改过）。query 做子串匹配，status 只列该状态的碎片。"""
        return nodes(query, status, limit)
