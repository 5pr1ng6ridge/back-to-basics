# Contracts (internal developer reference)

This file is the single agreement between modules. If you need something that is not here, do not invent a cross-module API — note it in your final report.

## Big picture

- Study root = an Obsidian vault. Machine state lives in `<vault>/.study/` (Obsidian hides dot-folders).
- The **MCP server is the only writer** of `.study/**`. It never calls an LLM; the host agent (Claude Code / Codex) does all model work.
- The same Python process also hosts the **viewer HTTP server** (Starlette + uvicorn in a background thread) that serves `harness/viewer/dist`, an SSE stream, and `POST /api/attempt`.
- Schemas: `harness/schemas/state/*.schema.json`, `harness/schemas/widgets/*.schema.json` (Draft 2020-12). Python validates with `study_harness.schemas`; the viewer validates widgets with ajv using the same files.
- Python: `harness/server` (uv project, Python 3.13, `uv run pytest`). The MCP SDK is **mcp 2.x**: `from mcp.server.mcpserver import MCPServer, Image, Context`; `from mcp.server.mcpserver.exceptions import ToolError`. FastMCP no longer exists.

## Conventions (all Python modules)

- Each feature module defines `def register(mcp: MCPServer) -> None` that declares its tools with `@mcp.tool()`. `server.py` imports modules listed in `MODULES` and calls `register`. Do not edit `server.py` except to fix your own module's registration.
- Tools return `dict` (serialized as JSON text, no structuredContent). Image-returning tools use `@mcp.tool(structured_output=False)` and return a list mixing `str` and `Image(path=...)`.
- User-facing errors: `raise ToolError("中文说明")`. Messages are read by the agent — say what to do next.
- Tool docstrings are the tool descriptions the agent sees: write them in Chinese, concise, include argument semantics.
- Never `print` to stdout. Use `logging.getLogger("study_harness.<module>")`.
- All file IO through `study_harness.store` (atomic writes, utf-8, JSONL with locks). Paths through `study_harness.context.Course` / `Study` properties.
- Time through `study_harness.paths.now()` / `now_iso()` (honors `STUDY_NOW`).
- Paths returned to the agent: absolute, forward slashes (`paths.posix`).
- Keep pure logic in plain functions (testable without MCP); `register` only wraps them.
- Tests: `harness/server/tests/test_<module>.py`, using fixtures in `tests/conftest.py` (`vault`, `course`, `strang_pdf`). Do not edit conftest.py; add local fixtures in your test file.

## Foundation (already written — use, don't rewrite)

| module | provides |
|---|---|
| `paths` | `HARNESS_DIR, SCHEMAS_DIR, TEMPLATES_DIR, VIEWER_DIST, KATEX_LINT, to_native(p), posix(p), find_root(start), sanitize_filename(name), now(), now_iso()` |
| `store` | `atomic_write_text/bytes, read_text, read_json, write_json, dumps_json, read_yaml, write_yaml, loads_yaml, dumps_yaml, file_lock(path), append_jsonl, read_jsonl, rewrite_jsonl (hold file_lock), sha256_text/file/bytes` |
| `context` | `Study(root)` (`study_dir, state_json, vault_yaml, srs_json, srs_log, course_ids(), active_id(), set_active(id), course(id?), vault_config()`), `Course(study, id)` (`dir, course_yaml, outline_yaml, progress_json, attempts_jsonl, sessions_jsonl, lessons_dir, lesson_md(u), lesson_keys(u), material_dir(sid), index_json(sid), text_dir(sid), ocr_dir(sid), cache_dir(sid), meta(), outline(), progress(), index(sid), material(sid), viewer_port()`), `open_root(root)`, `get_study()`, `get_course(course=None)`, `default_port(id)` |
| `schemas` | `validate_state(name, obj) -> list[str]`, `validate_widget(type, obj) -> list[str]`, `WIDGET_TYPES` |
| `labels` | `pdf_to_printed(index, pdf)`, `printed_to_pdf(index, printed) (ValueError)`, `parse_section(title)`, `section_for_pdf(index, pdf)`, `cite_label(material, index, printed)`, `obsidian_link(material, index, printed)` |

## File layout inside a vault

```
<vault>/
  AGENTS.md  CLAUDE.md  00-home.md
  01-日志/ 10-概念与定理/ 20-方法与习题/ 30-衍生与拓展/ 40-课程/<课程标题>/MOC.md  来源/<sid>.pdf
  .study/
    vault.yaml          # folder mapping (see tests/conftest.py for the shape)
    state.json          # {"active": "<course id>"}
    srs.json  srs-log.jsonl
    <course>/
      course.yaml outline.yaml progress.json attempts.jsonl sessions.jsonl
      lessons/<unit>.md  lessons/<unit>.keys.json
      materials/<sid>/index.json  text/p0098.md  ocr/p0098.txt  cache/p0098.png
```
Page files use the zero-padded **PDF index**: `p{pdf:04d}`.

## Cross-module Python functions (exact signatures)

Owner in brackets. Callers must import lazily inside functions (`from . import srs`) and tolerate `ImportError` while modules are being developed in parallel.

```python
# pages.py  [W1]
def render_page(course: Course, sid: str, pdf: int) -> Path
    """Cached PNG at cache/p{pdf:04d}.png using index['render'] (long_edge, gray, crop). Renders on demand."""
def ingest(course: Course, sid: str, pdf_path: Path, *, title: str | None = None, short: str | None = None) -> dict
def detect_labels(page_texts: dict[int, str], page_count: int) -> list[dict]   # pure; labels ranges

# transcripts.py  [W1]
def get_transcript(course: Course, sid: str, pdf: int) -> str | None
def ocr_text(course: Course, sid: str, pdf: int) -> str | None

# course.py  [W1]
def get_units(course: Course) -> list[dict]          # outline units merged with progress state: [{id,title,chapter,state,has_lesson,pages}]
def find_unit(course: Course, unit: str) -> dict      # outline unit dict; ToolError if missing
def update_progress(course: Course, unit: str, *, state: str | None = None, bookmark: dict | None = None) -> dict

# lint.py  [W4]
def lint_markdown(course: Course, md: str, *, unit: str | None = None, kind: str = "lesson") -> dict
    """{'errors': [...], 'warnings': [...]}; kind: lesson | transcript. Checks math delimiters, KaTeX (batch via node KATEX_LINT; skip with warning if unavailable), widget fences (lesson only), cite: links."""
def extract_widgets(md: str) -> list[tuple[str, dict | None, str | None, int]]   # (type, parsed json or None, json error, line)

# attempts.py  [W4]
def record(course: Course, *, unit: str, item: str, kind: str, answer, verdict: str, checker: str,
           via: str, hints: int = 0, detail: str | None = None) -> dict
def pending(course: Course, *, mark_seen: bool = True, limit: int | None = None) -> list[dict]
    """Default: all unread records in file order. With limit: newest first; select and mark only returned records under one lock.
    Hooks preview with mark_seen=False, limit=10; they instruct the agent to call attempts_pending() for complete answers before feedback."""
def pending_count(course: Course) -> int
def grade_with_keys(course: Course, unit: str, item_local_id: str, kind: str, answer) -> dict   # {verdict, checker, detail}

# viewer_http.py  [W4]
def ensure_viewer(course: Course) -> str    # starts server thread if /health on the port isn't this vault+course; returns base URL
def viewer_url(course: Course, unit: str | None = None) -> str   # http://127.0.0.1:<port>/#/lesson/<unit>

# mathcheck.py  [W2]
def check(kind: str, answer, expected, *, vars: list[str] | None = None, tol: float | None = None) -> dict
    """{'ok': bool | None, 'detail': str, 'counterexample'?: dict}. kinds: numeric|vector|matrix|expr|mcq|predict.
    answer may be a string ('3/2', '[1,-2]', '[[1,0],[2,1]]', 'x^2-1', LaTeX like '\\frac{3}{2}') or JSON value.
    Symbolically proved equality -> True; counterexample -> False. Finite samples alone never prove identity.
    Unresolved equality -> None (JSON null), mapped by attempts to verdict pending for tutor review.
    Unparsable answer -> ok False with detail starting '无法解析'. Never raises for bad user input."""
def compute(op: str, A, b=None) -> dict      # rref|elim|lu|inv|det|solve|nullspace|rank ; exact rationals; returns {'result':..., 'steps':[...], 'latex':...}

# srs.py  [W2]
def due_count(study: Study) -> int
def due(study: Study, limit: int = 20) -> list[dict]

# notes.py  [W2]
def home_update(study: Study) -> dict
def moc_regen(course: Course) -> dict
def get_note(study: Study, id: str) -> dict | None   # read-only lookup by frontmatter id (used by srs; note_get delegates to it)
```

## MCP tools (bare names; skills reference these names)

| owner | tools |
|---|---|
| W1 course.py | `vault_init(root)`, `course_create(id, title, rigor="undergrad", language="zh")`, `course_open(root=None, course=None)`, `course_get(course=None)`, `outline_get()`, `outline_save(yaml_text)`, `progress_update(unit, state=None, anchor=None, step=None, note=None)` |
| W1 pages.py | `source_ingest(sid, pdf_path, title=None, short=None)`, `source_set_labels(sid, ranges)`, `source_toc(sid, max_level=None)`, `page_resolve(sid, printed=None, pdf=None)`, `page_image(sid, printed=None, pdf=None, count=1, inline=False)` |
| W1 transcripts.py | `page_text(sid, printed=None, pdf=None, count=1, layer="best")`, `transcript_save(sid, pdf, markdown, model)`, `transcript_status(sid, printed_from, printed_to)`, `text_search(query, sid=None, regex=False, limit=20)` |
| W4 lessons.py | `lesson_save(unit, markdown, keys=None, mode="replace", section=None)` supports `replace`, `append`, and `section`. `lesson_get(unit)` includes `sections`. |
| W4 attempts.py | `attempt_record(unit, item, kind, answer, expected=None, hints=0, verdict=None, detail=None)`, `attempts_pending()` |
| W2 mathcheck.py | `math_check(kind, answer, expected, vars=None, tol=None)`, `math_compute(op, A, b=None)` |
| W2 notes.py | `note_upsert(kind, id, title, fields=None, sections=None, cites=None, expected_sha=None)`, `note_get(id)`, `note_find(query, kind=None, limit=20)`, `log_append(markdown, unit=None)` |
| W2 srs.py | `srs_add(note, types=["explain"])`, `srs_due(limit=10)`, `srs_review(card, rating)` |

`course_get` returns `{root, course:{id,title,rigor,language,materials}, units:[...get_units], bookmark, due:int, pending:int, invalid:[{file, errors}], viewer:url|None}`.

## Lesson Markdown

- Standard Markdown + GFM + `$...$` / `$$...$$` math. `\(...\)` and `\[...\]` are lint **errors**.
- Citations: `[§2.3 p.78](cite:<sid>/<printed>)` — printed page label. Lint: sid must be a course material, printed must resolve; outside the unit's page range is a **warning**.
- Widgets: fenced block, info string `widget:<type>`, body = one JSON object validated by `schemas/widgets/<type>.schema.json`:
  ````
  ```widget:quiz
  {"v":1,"id":"q1","prompt":"$2x=3$，$x$=?","kind":"numeric"}
  ```
  ````
  Widget `id`s are unique within a lesson. A `quiz` (non-text) or graded `predict` needs `keys.items[id]`; missing key = lint **error** for quiz, fine for predict.
- Headings: `## ` steps. A bookmark `anchor` is the exact heading text (without `#`s); the viewer scrolls to the heading whose text equals it.
- `lesson_save(mode="append")` appends Markdown to the lesson. `lesson_save(mode="section", section=...)` replaces a named `##` section in an existing lesson. Pass the heading text with optional leading `#`s. The section runs through the line before the next `#` or `##` heading outside fenced code, or through the end of the lesson. Start the replacement with a `##` heading and include additional `##` headings to insert sections after it. Both modes merge keys and validate the combined lesson before writing. `lesson_get(unit)` returns the ordered `##` heading texts outside fenced code in `sections`.
- `attempt_record` takes the lesson widget ID as `item`. It still records the answer when the lesson or widget is missing, and returns a `warnings` list explaining that the answer will not appear in the lesson. The warning is only in the response.

## Viewer HTTP API (W4 implements in Python, W3 consumes)

Base `http://127.0.0.1:<course.viewer_port()>`. JSON unless noted. CORS not needed (same origin); dev Vite server proxies `/api` and `/health`.

| method & path | response |
|---|---|
| `GET /health` | `{"app":"study-harness","root":"<posix vault>","course":"<id>","version":"0.1.0"}` |
| `GET /api/course` | `{"course":{"id","title","rigor","materials":[{"id","title","short","type","page_count"}]},"units":[{"id","title","chapter","state","has_lesson","pages":{"sid","printed":[a,b]}}],"bookmark":{...}|null}` |
| `GET /api/lesson/{unit}` | `{"unit","title","md","mtime"}`; 404 `{"error"}` if no lesson. **Never includes keys.** |
| `GET /api/resolve/{sid}/{printed}` | `{"sid","printed","pdf","section","label","page_count"}`; 404 if unresolvable |
| `GET /api/page/{sid}/{pdf}.png` | `image/png` (rendered on demand, cached) |
| `GET /api/printed/{sid}/{pdf}` | `{"sid","pdf","printed"}` (printed may be null) |
| `GET /api/events` | `text/event-stream`. Events: `lesson` `{"unit","mtime"}` when a lesson file changes; `progress` `{"bookmark", "units"}` when progress.json changes; `ping` every 15 s. Server polls mtimes every 0.5 s. |
| `POST /api/attempt` | body `{"unit","item","kind","answer"}` (`item` = widget id, local to the unit) → `{"verdict":"correct|incorrect|partial|pending","detail":str|null}`. Never returns the expected answer. Records via `attempts.record(..., via="viewer")`. |
| `GET /` and `/assets/*` | static files from `harness/viewer/dist` (SPA, hash routing `#/lesson/<unit>`, `#/outline`) |

Attempt `answer` shapes: numeric/expr → string; vector → array of strings; matrix → array of arrays of strings; mcq → string or array of choice ids; text/predict(text) → string; elimination (rowreduce submit) → `{"ops":[{"op":"eliminate","i":2,"j":1,"l":"2"}...],"result":[[...]]}`; lincomb2d submit → kind `vector`, answer = coefficient values as strings.

## Notes (W2)

- `vault.yaml` folders map kinds → folder. File name = `sanitize_filename(title) + ".md"`. Lookup by frontmatter `id` (scan the mapped folders; cache by mtime).
- Frontmatter keys (flat, Obsidian Bases-friendly): `id, kind, title, aliases, courses, cites, status (skeleton|drafted|understood|mastered), understanding (empty|submitted|reviewed), understand, compute, prove (0–5 ints), updated` + kind-specific: concept/theorem/definition `prereqs`; method/exercise `uses, source_problem, difficulty, answer_check`; connection/extension/application `links, origin (my-question|ai-suggested|other-source)`.
- Body sections are `## ` headings. Template order for concept-like kinds: `一句话直觉, 形式定义, 最小例子与反例, 证明要点 (theorem only), 我容易误解的点, 我的理解, AI 审阅, 相关链接, 出处`; method: `适用场景, 步骤, 易错点, 典型题, 我的理解, AI 审阅, 相关链接, 出处`; exercise: `题目, 我的解答, 参考解, 错因, 涉及概念, AI 审阅, 出处` (here `我的解答` is the protected user section); connection-like: `联系, 应用, 历史, 延伸阅读, 我的理解, AI 审阅, 出处`.
- **Protected sections** `我的理解` and `我的解答` are user-only: never modified once the file exists (byte-exact). New notes get the heading plus `%% 用自己的话写…… %%`.
- `cites=[{"sid","printed"}]` → frontmatter `cites` = list of `labels.obsidian_link(...)` strings and an auto-generated `出处` section.
- `expected_sha` (sha256 of the whole file as read by `note_get`) mismatch → ToolError with the current sha; merge semantics otherwise (only provided sections/fields change; user-added sections and order are preserved).

---

# v0.2 — multi-course vault, shared library, tracks, cross-material planning

This section **supersedes** the earlier text wherever they conflict.

## Vault layout 2

```
.study/
  vault.yaml            # + viewer: {port: 4698}  (vault-level; one viewer per vault)
  state.json            # {"last": "<course id>"}  (legacy key "active" is read as last)
  srs.json srs-log.jsonl
  library/<sid>/        # shared materials: index.json text/ ocr/ cache/ map.yaml sizes.json
  <course>/             # course or track: course.yaml outline.yaml progress.json attempts.jsonl sessions.jsonl lessons/
```
The reserved course ids are `library` and `explore`. A layout-1 vault (materials under `.study/<course>/materials/<sid>/`) still works through path fallback in `Study.material_dir`; `vault_upgrade` moves it to layout 2.

## context (done)

- `Study`: `library_dir, material_dir(sid), index_json(sid), text_dir(sid), ocr_dir(sid), cache_dir(sid), map_yaml(sid), material_ids(), index(sid)` (ToolError if missing), `material(sid) -> {id,type,title,short,pdf}` (library metadata; title/short from index.json, else from any course.yaml), `material_courses(sid), layout() -> 1|2, course_ids(), regular_course_ids(), last_id(), active_id(), set_active(cid), course(cid=None), viewer_port()`.
- `Course`: material path methods delegate to the library; `material(sid)` returns library metadata for ANY library material (ToolError only if not in the library); `attached(sid)` = listed in this course.yaml; `kind` (`course` | `track` | legacy `explore`), `is_track`, `is_explore` (legacy compatibility); `viewer_port()` = vault port.
- Current course: explicit arg > this process's `set_active` > state.json `last` > the only regular course. `course_open(course=...)` must call `study.set_active`. Hooks (separate processes) only see state.json `last`.
- `context.EXPLORE_ID = "explore"`, `context.RESERVED_IDS`, `context.default_port(course_id)` (layout-1 port, used only by migration).

## Schema changes (done)

- `course.yaml` uses `kind: course|track|explore`, with `explore` accepted for unmigrated vaults. Track metadata includes `goal` (non-empty string), `status` (`active`, `paused`, or `done`, default `active`), and optional `origin`. An origin is exactly one of `{fragment}` or `{course, unit}` and may include `quote` up to 500 characters. Promotion records `promoted` as an ISO date and preserves track metadata. `viewer` is deprecated.
- index.json: optional `title`, `short` (ingest writes them).
- outline unit: id pattern `^[a-z][0-9A-Za-z.\-]*$`; only `id,title` required (`pages` optional); new `mode: learn|bridge|check|skip` (skip ⇒ `skip_reason` required), `requires_concepts: [note id]`, `question`, `related: [{course, unit}]`. Outline-level `skipped: [{sid, section?, printed?, reason}]`.
- Progress bookmark steps include `diagnostic` and `track`. Existing `explore` bookmarks remain valid.
- new `map` (`.study/library/<sid>/map.yaml`): `{v, sid, sections:[{id, title, printed|pdf:[a,b], kind: core|example|application|exercise|review|appendix|aside, concepts:[id], uses?:[id], level?, note?}]}`.

## W1 — core (course.py, pages.py, transcripts.py, lint.py, migrate.py; lessons.py only if needed)

- Materials are library-level. Every page/transcript/search tool accepts any library sid (no "attached to course" requirement). `text_search(query, sid=None, regex=False, limit=20, scope="course")`: scope `course` = current course's attached materials, `all` = whole library.
- `source_ingest(sid, pdf_path, title=None, short=None)`: writes into `.study/library/<sid>/` (index has title/short) and attaches to the current course. Same sid + same sha256 already in library ⇒ no re-extraction, just attach (+ update title/short if given). Same sid, different sha ⇒ ToolError (choose another sid).
- `source_attach(sid)` attaches an existing library material to the current course; `source_list()` → `{materials:[{id,title,short,page_count,transcribed:int,courses:[id],has_map:bool}]}`.
- `vault_init` creates an empty vault. `course_create` rejects reserved ids and selects the new course for this conversation.
- `course_list()` returns `{last, current, courses}`. `course_summaries(study)` supplies the rows for that tool, `/api/courses`, and `home_update`. Every row contains `{id,title,kind,units_total,units_done,bookmark,next_ready,pending}`. `next_ready` is `{id,title}` or `null`. Track rows also contain `{goal,status,origin,created}`.
- `course_get(course=None)` additionally returns `kind`, `others:[{id,title,kind,bookmark}]`, and `upgrade_needed`, which is true for layout 1, an unmigrated explore course, or an existing `questions.jsonl`. It reports missing state files and includes `viewer` after `ensure_viewer`. For tracks it also returns `goal`, `status`, and the resolved `origin`.
- `outline_save` requires sids in `pages`, `extra_sources`, and `skipped` to exist in the library. `mode: skip` units satisfy prerequisites. Saving an outline or completing a unit unlocks eligible units. `get_units` includes `mode` (default `learn`) and includes `pages` when present.
- Citations must reference existing library material. Regular course lessons warn about pages outside the unit's `pages` and `extra_sources`. Tracks may cite any library pages without the unit range warning, and promotion applies regular course linting.

## Tracks and upgrade

- `track_create(id, title, goal, stations, origin=None)` creates and selects a track. `id` follows the course slug rules and must be unique. Start with 3–5 stations. The tool accepts 1–8, each a title string or `{title, objectives?, concepts?, question?}`. It validates the course, outline, progress, and origin target before saving. It numbers stations `s1`, `s2`, …, sets `chapter` to the track title, and opens all stations as `ready` with a `null` bookmark. Tracks start with an empty materials list. A fragment origin adds a unique `branches` backlink to the fragment frontmatter. The result is `{course, title, units, url}`, where `url` is `null` if the viewer URL is unavailable.
- `track_update(track=None, add=None, status=None, goal=None, title=None, promote=False)` defaults to the current track. It appends stations as `sN`, up to 40 total, and renaming a track updates each station's chapter. `promote=True` requires a textbook attached with `source_attach` and changes the kind to `course`. The result is `{course, kind, status, goal, units}`.
- A resolved origin (`OriginRef`) is `{type: "fragment", id, title}` or `{type: "unit", course, unit, title, course_title}`. Titles that cannot be resolved are `null`. `quote` is included if present. A track without an origin returns `origin: null`.
- `capture` stores parked questions as fragments, optionally recording their course and unit. See `NODES.md` for the frontmatter and node endpoint. `topic_create`, `question_add`, `question_list`, and `question_close` have been removed.
- `vault_upgrade()` backs up `.study` to `<vault>/.study-backup/<timestamp>/`, excluding caches and locks. It moves legacy material folders to the shared library, merges equal-hash copies, reports differing hashes as conflicts, and pins the old viewer port if needed. It moves the legacy state key `active` to `last`.
- The upgrade removes an empty `.study/explore/`. If it has outline units, lessons, or attempts, it changes the course to an active track titled `自由探索（旧专题）` with goal `旧的自由探索专题`, preserving the existing unit ids and records.
- Open `questions.jsonl` rows become seed fragments with `source: chat`. A surviving course association is copied into `from` along with its unit when present. The original file, including done and dropped rows, is archived as `questions.migrated.jsonl`.
- When explore is removed, `last: explore` is replaced with the regular course that has the latest bookmark, or cleared if none has a bookmark. The upgrade removes `explore` from note `courses` frontmatter and preserves the body byte for byte.
- The result is `{backup, moved, merged, conflicts, port, explore, fragments_from_questions, notes_updated}`. `explore` is `"removed"`, `"converted"`, or `null`. `notes_updated` lists vault-relative paths. Repeating a completed upgrade makes no further changes and returns `backup: null`.

## W2 — viewer HTTP, attempts, hooks, notes, scripts/serve_viewer.py

One viewer per vault on `study.viewer_port()`. `ensure_viewer(course_or_study) -> base` (`http://127.0.0.1:<port>`), reuse if `/health` app+root match. `viewer_url(course, unit=None)` → `http://127.0.0.1:<port>/c/<course id>/` or `.../c/<course>/#/lesson/<unit>` (unit percent-encoded).

HTTP (JSON):

| path | response |
|---|---|
| `GET /health` | `{"app":"study-harness","root":posix,"version":"0.2.0"}` |
| `GET /` , `/c/{course}/` | viewer index.html (`/c/{course}` without slash → 307 to slash); unknown course → 404 page |
| `GET /assets/{path}`, `/c/{course}/assets/{path}` | built assets (Vite `base: './'` makes them relative) |
| `GET /api/courses` | `{last, due, courses}`, with `courses` from `course_summaries(study)`. `last` is a course id or `null`, and `due` is an integer. |
| `GET /api/materials/{sid}` and `/c/{course}/api/materials/{sid}` | `{"sid","title","short","page_count","printed":[label|null per page, index 0 = PDF page 1],"sizes":[[w,h] in PDF points per page]}` (sizes cached in `library/<sid>/sizes.json`, computed with pypdfium2 under the pages module PDFium lock) |
| `GET /api/page/{sid}/{pdf}.png`, `/api/resolve/{sid}/{printed}`, `/api/printed/{sid}/{pdf}` and the same under `/c/{course}/api/...` | as v0.1, any library material |
| `GET /c/{course}/api/course` | `{course, units, bookmark}`. `course` contains `{id,title,kind,rigor,materials}`, with attached materials only. A track adds `{goal,status,origin}`. |
| `GET /c/{course}/api/lesson/{unit}` | as v0.1 |
| `GET /c/{course}/api/attempts/{unit}` | `{"items":{"<local id>":{"answer":<latest viewer answer, else latest answer>,"verdict","detail":str|null,"at":<latest record at>,"count":<number of viewer submissions>,"reviewed":bool (latest record via chat),"from_chat":bool (displayed answer from chat because there is no viewer answer)}}}`. Never reads keys. |
| `POST /c/{course}/api/attempt` | as v0.1 |
| `GET /c/{course}/api/events` | SSE `lesson {unit,mtime}`, `progress {bookmark,units}`, `attempts {units:[id]}` (attempts.jsonl grew; units of the new rows), `ping` |

Old root paths `/api/course`, `/api/lesson/*`, `/api/attempt`, `/api/events` are removed (the frontend uses relative `api/...`).

- attempts.py: `def latest_by_item(course, unit) -> dict` (the `items` object above). `attempts_pending(course=None)`: course id optional (default current course).
- `hooks_cli` session-start shows courses with bookmark details and one `支线「<title>」：<done>/<total> 站` line per track, plus due cards, pending attempts, and the last-used course. It asks the agent to call `course_open(course=...)` before teaching. Prompt-submit previews pending attempts across courses without consuming them and instructs `attempts_pending(course=<id>)`.
- The learning home page shows progress, bookmark, next ready unit and a continue link for each regular course. The `支线` section shows active tracks first and paused tracks second. Each track line includes its MOC link, station progress, fragment origin link when resolvable, `已搁置` when paused, and a continue link. The section is omitted when there are no active or paused tracks.
- Successful `course_create`, `outline_save`, `progress_update`, `lesson_save`, `track_create`, `track_update`, and `note_upsert` calls refresh the affected course maps and the learning home page. Note changes affect courses that list or reference the note, including courses whose association was removed. `capture`, `place`, `srs_add`, and `srs_review` refresh the home page. `vault_upgrade` also refreshes the home page and can refresh maps with affected viewer links or course metadata.
- The first successful `course_get`, `course_open`, or `course_list` in an MCP process refreshes the home page for the current review schedule. `course_open` also refreshes the home page when switching vaults. Regeneration writes a page only when its text changes. A regeneration failure is logged to stderr and appended to the tool result's `warnings` as `课程地图/首页没能自动更新：<reason>`. The tool's primary changes still succeed.
- `note_upsert(..., cites=None, cites_mode="merge")` attaches notes to the current course or track and validates `fields.source_fragment`. `merge` combines cites in stable order, and `replace` replaces them. The `出处` section is regenerated. Cites can use any library material. For concept-like notes, optional `记号与材料对照` appears before `相关链接`.
- `scripts/serve_viewer.py <vault>`: vault-level viewer (no course argument needed).

## Knowledge map (`materialmap.py`, `concepts.py`)

- `material_map_get(sid)` → `{sid, map: dict|None, yaml: str, sections: int}`; `material_map_save(sid, yaml_text)` → `{ok, errors, warnings, sections}`: schema `map`; ids unique; ranges inside the material (printed resolvable via labels, in order); overlapping ranges = warning; writes `study.map_yaml(sid)` under its lock.
- `outline_coverage(sid=None)` for the current course: for each material referenced by the outline (or just `sid`) that has a map, classify every map section: `covered` (overlaps a unit's `pages`/`extra_sources` range; list `[{unit, mode}]`), `skipped` (outline `skipped` by section id or range), `unassigned`. Return `{materials:[{sid, sections:[{id,title,printed|pdf,kind,status,units}]}], summary:{covered,skipped,unassigned}, no_map:[sid]}`.
- `concept_status(concepts=None, query=None, limit=50)`: concept ids from the list, or matched by note id/title/alias substring for `query`, or (neither) all concepts found in notes, maps and outlines (capped by limit). For each: `{id, note:{title,path,kind,status,understanding,understand,compute,prove}|None, srs:[{card,type,due,stability,difficulty,reps,lapses,last_review}], units:[{course,unit,title,state,mode}]` (outline units whose `concepts` include it, all courses), `materials:[{sid,section,title,printed|pdf,kind}]` (maps whose concepts include it), `used_by:[{sid,section}]` (maps whose uses include it), `evidence:{attempts,correct,partial,incorrect,pending,last_at}` (attempts in units listing the concept, all courses; count each item's latest record only)`}`. Read-only, never raises for a missing note.

## W4 — viewer frontend

- Routing: pathname `/c/<course>/` = course app; `/` = home (courses from `/api/courses`); `/` with a legacy hash `#/lesson/<u>` or `#/outline` → `location.replace('/c/<last>/' + hash)`. All course API calls are relative (`api/...`), so they resolve under `/c/<course>/`. Header links back to the home ("全部课程").
- Source pane: wide screens (≥ 1000 px): pane docked on the right, fixed below the header, own vertical scroll; lesson keeps using window scroll (existing follow/scroll-restore logic unchanged) with right margin = pane width; draggable divider, width persisted (localStorage). Narrow: overlay drawer. Continuous vertical scroll of all pages of the material: placeholder heights from `sizes` (cropped images differ slightly; allow reflow), images only near the viewport, label per page `p.<printed> · PDF <n>`, current-page indicator, jump box (printed page, or `#<pdf>`), zoom (fit/125/150/200), material switcher (attached + cited), header toggle "原书". Clicking a cite chip opens/keeps the pane, scrolls to the page and highlights it briefly; last page per sid remembered. Esc closes the overlay; in docked mode Esc closes only when focus is inside the pane.
- Callouts: lessons and notes render Obsidian callouts (`> [!type]` / `[!type]-` folded / `[!type]+` open, optional title) as `aside.callout` or `details.callout`; `extend` is the lesson 拓展 box. Widgets inside a callout work as in the body. When the restored answer came from `attempt_record` (`from_chat`), the widget shows 「在对话里作答」 instead of a submission count.
- Submission restore: LessonView fetches `api/attempts/<unit>` with the lesson and again on SSE `attempts` events that include the unit; widgets read their entry from context. quiz: input restored from answer + verdict + "已提交 N 次" + time; predict: locked/revealed with the chosen answer; rowreduce: replay ops (fallback: show saved result matrix); lincomb2d: coefficients restored. Restored state must NOT auto-resubmit (lincomb hit / rowreduce done). Later server updates (e.g. tutor review in chat) update the verdict display but never overwrite text the learner is editing. Show "导师审阅" when `reviewed`.

## Page labels with prefixes (parent, labels.py)

Multi-volume scans restart numbering, so a label range may carry `prefix` (index schema: pattern `^[0-9A-Za-z]+-$`): `{"pdf":[551,1221],"style":"arabic","start":1,"prefix":"2-"}` gives printed labels `2-1 … 2-671`; `cite:<sid>/2-45` cites one unambiguously. Printed labels are always strings in tool output. Outline `pages` / `extra_sources` / `skipped` and map sections take `printed: [a, b]` (integers or label strings) or `pdf: [a, b]`; `exercises[].printed` is int or string. Compare and iterate ranges only through `labels.resolve_range(index, source) -> (lo_pdf, hi_pdf)` (ValueError when invalid or reversed), never through `range()` over printed values. A PDF without any text layer (scan without OCR) must ingest: labels all `none`, empty TOC entries except bookmarks, and a warning that labels/TOC have to be read from page images and set with `source_set_labels`.

## Figures and note images

- In a lesson, a `widget:figure` fence holds a `figure.schema.json` object. `figure.check(fig)` returns semantic errors after schema validation. Figures are ungraded. `figure.render_svg(fig)` renders the checked figure’s initial state as a deterministic SVG.
- `figure_save(figure, name, overwrite=False)` validates and saves an SVG for an Obsidian note, fragment, or course map. It writes to `folders.figure` in `vault.yaml` (default `图示`) and returns the vault-relative `path` and Obsidian `embed`. Identical content is reused. Replacing different content requires `overwrite=True`.
- The desk resolves note image embeds by vault-relative path or filename. `GET /api/vault-file/{path}` serves PNG, JPEG, GIF, SVG, WebP and BMP from visible paths within the vault, with a restrictive Content Security Policy and `Cache-Control: no-cache`.

## Teaching prompts and modes

- Defaults ship in `prompts/main.md` and `prompts/modes/<id>.md` (frontmatter `name`, `hint`). Personal edits, custom modes, the default mode and each course's mode live in `<vault>/.study/teaching.json`; untouched defaults follow harness updates.
- In the sidebar both prompts travel in `<desk-context>`: in full the first time, after an edit and after compaction (Claude Code records a conversation's system prompt once, so edits there would not arrive). Elsewhere the session-start hook gives the main prompt (`STUDY_DESK_CHAT=1` marks the sidebar) and `course_get().teaching` the course's mode.
- **Formula keys** (`mathkeys.py`): `course.yaml` `math_keys: [{tex, insert?, label?}]` (≤24; `tex` is shown, `insert` is typed with `#` slots, no `$`; absent = the desk's built-in set). MCP `math_keys_set(keys=None, course=None)` (null restores the built-in set); `course_get()` and `GET /c/{course}/api/course` return `math_keys` (null when built-in or invalid). `POST /api/teaching/keys {course, keys}` (sidebar auth + same origin) → `{course, math_keys}`. The desk shows the keys above text answers (docked over the on-screen keyboard on touch screens), behind Σ in the sidebar composer, and on the settings page per course.
- The end of a lesson has a 「继续」 button (`LessonContinue`). It sends straight to the sidebar conversation through `DeskChatContext`; on narrow screens the sidebar stays closed and the button shows progress.
- `#/settings` edits prompts through `/api/teaching`, with the same access rule as the sidebar.

## Desk chat sidebar

- Sidebar endpoints require a loopback client or a paired LAN/Tailscale device. `POST` requests also require a same-origin write.
- `GET /api/chat/sessions` returns `{sessions, current}`, where `current` is the started session id or `null`. Up to 30 local Claude Code transcripts with learner prompts are listed by descending modification time. Each entry has `{id,title,updated,started,prompts,entrypoint,desk,current}`. `updated` is the file mtime in local ISO format and `started` is the transcript's first entry timestamp or `null`. `desk` marks sessions that included desk context.
- `POST /api/chat/switch` takes `{id}` and returns `{ok: true}`. It restores the transcript into the sidebar and the next send resumes that Claude Code session. Invalid ids return 400, missing transcripts 404, and a busy session 409.
- `POST /api/chat/send` accepts `images`, an optional list of up to four `{data,media_type,label?}` entries. `data` is base64 with an optional `data:image/…;base64,` prefix. PNG, JPEG, WebP and GIF are supported, up to 3,750,000 bytes and 8,000 pixels per side per image. Labels can have up to 200 characters. `text` may be empty when an image is attached.
- Sidebar user items include `images: [{id,label?}]` when they have attachments. Image bytes live in `<vault>/.claude/desk-images/` under content-based filenames. The sidebar state stores only the references and labels.
- `GET /api/chat/image/{name}` serves a stored image with its media type, `X-Content-Type-Options: nosniff`, `Content-Security-Policy: default-src 'none'`, and `Cache-Control: private, max-age=31536000, immutable`. Invalid or missing names return 404.
