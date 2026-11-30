# 节点与碎片（v1 契约）

目标：在书桌或 AI 对话里随手存一段内容（碎片），AI 把它归到一个领域、连上已有节点、写理解草稿并提一个问题；书桌能打开任一节点，看到它「连到」和「被谁连到」的节点并点过去。

## 节点

节点 = 学习库里带 `id` 的笔记，或一条碎片。

- 现有笔记：`vault.yaml` 的 `folders` 里各 kind 对应目录下的 `*.md`（与 `notes._all_notes` 相同的发现规则）。
- 碎片：`folders.fragment` 指定的目录，新库为 `灵感碎片`，未配置此项的旧库仍读 `05-碎片`。`kind: fragment`。

节点 id 全库唯一。碎片 id 形如 `f-20261125-1`（当天序号，取该目录已有最大序号 + 1）。

## 碎片文件

刚存下（待归位）时文件名为 `<id>.md`；归位后改名为 `<净化后的标题>.md`，重名时为 `<标题> (<id>).md`。之后再归位不再改名。

```markdown
---
id: f-20261125-1
kind: fragment
title: 矩阵求逆和撤销操作
source: chat            # desk | chat
from: {course: linear-algebra, unit: u2}
branches: [inverse-matrices]
captured: '2026-11-25T12:00:00+08:00'
placed: '2026-11-25T12:03:00+08:00'   # 归位后才有
domain: 理学/数学                     # 归位后才有
links:                                # 归位后才有；可为空列表
- id: inverse-matrix
  why: 都在讲「怎么把一步操作撤回」
draft_sha: <sha256 of 理解（草稿）段正文>   # 归位后才有
updated: '2026-11-25T12:03:00+08:00'
---

# 矩阵求逆和撤销操作

## 原文

<粘贴的原文，逐字保留>

## 理解（草稿）

<AI 写的 2–4 句草稿，学习者直接在这里改>

## 想一想

<AI 提的一个问题>

## 相关

- [[逆矩阵]]：都在讲「怎么把一步操作撤回」
```

- 待归位时只有 `原文` 一段；`title` 为空字符串，`# 标题` 行用原文前 20 个字符。
- 「原文」由工具逐字写入，之后任何工具都不改它。
- `from` 可选，记录暂存疑问时的课程 id 和可选的单元 id。`branches` 可选，按创建顺序记录以此碎片为起点的支线 id，同一个 id 只存一次。书桌按支线的 `origin.fragment` 读取关联。
- 「相关」段由 `links` 生成（目标节点的标题做双链，Obsidian 关系图可见）；每次归位重写。
- 「理解（草稿）」不是受保护的「我的理解」：AI 可以写，但学习者改过后不再覆盖（见下文）。

### 状态（读取时计算，不存）

| 状态 | 条件 |
|---|---|
| `seed` 待归位 | 没有 `placed` |
| `placed` 已归位 | 有 `placed`，且「理解（草稿）」正文（去首尾空白）的 sha256 等于 `draft_sha` |
| `sprout` 发芽 | 有 `placed`，且草稿正文与 `draft_sha` 不同（学习者改过） |

## 领域

`domain` 为 `门类` 或 `门类/一级学科`。门类取《研究生教育学科专业目录（2022 年）》的 14 个：哲学、经济学、法学、教育学、文学、历史学、理学、工学、农学、医学、军事学、管理学、艺术学、交叉学科。只校验第一段属于这 14 个；第二段自由填写（建议用一级学科名，如 `理学/数学`、`工学/计算机科学与技术`）。

## 连线（图）

有向边 `A → B`，B 必须能解析成节点：

1. 碎片的 `links[].id`（带 `why`）。
2. 任意节点正文里的 Obsidian 双链 `[[X]]`、`[[X|显示名]]`、`[[X#小节]]`：X 按 节点标题 → `aliases` → 文件名（不含 `.md`）依次匹配。`X` 以 `.pdf` 结尾或含 `.pdf#` 的（课本引用）不算边。解析不到的记为缺失。
3. 概念类笔记 `prereqs` 里的 id；方法类笔记 `uses` 里的 id。

同一对 `A → B` 合并为一条；有 `why` 时保留 `why`。「被谁连到」是反向边。

## MCP 工具（新增 3 个）

### `capture(text: str, source: str = "chat", course: str | None = None, unit: str | None = None) -> dict`

存一条待归位碎片，也可暂存「以后再问」的疑问。`text` 去首尾空白后非空且不超过 20000 字符。`source` 为 `chat` 或 `desk`。指定 `course` 或 `unit` 时校验课程和单元，然后写入 `from`。只给 `unit` 时使用当前课程。返回 `{id, path, status: "seed", url}`，`url` 为书桌节点页地址，书桌没启动时为 `null`。

### `place(id: str, title: str, domain: str, links: list[{id, why}], draft: str, question: str) -> dict`

归位或重新归位一条碎片。

- `title`、`draft`、`question` 非空；`domain` 合法；`links` 最多 5 条，每条 `id` 必须是已存在的节点且不是自己，`why` 非空。校验失败时不写入，错误信息说明哪里不对（未知 id 时列出最接近的几个标题）。
- 写入 `title`、`domain`、`links`、`placed`（首次）、`updated`，重写「相关」「想一想」两段。
- 草稿：当前状态是 `seed` 或 `placed` 时写入 `draft` 并更新 `draft_sha`；是 `sprout`（学习者改过）时保留学习者的文字，返回 `warnings` 说明。
- 首次归位时按上文规则改名。
- 返回 `{id, path, status, url, warnings}`。

### `nodes(query: str | None = None, status: str | None = None, limit: int = 200) -> dict`

列出节点的紧凑索引，供 AI 选相关节点、找待归位碎片。

- 每项：`{id, kind, title, aliases, domain, status, summary}`。`summary` 为一句话：概念类笔记取「一句话直觉」段，碎片取草稿（没有时取原文），截断到 80 字符。`domain`/`status` 只有碎片有。
- `query`：在标题、别名、id 和正文中做与 `note_find` 相同的去空白、忽略大小写子串匹配。
- `status`：只列这种状态的碎片（`seed` / `placed` / `sprout`）。

## 书桌 HTTP（库级，无课程前缀）

| 方法与路径 | 说明 |
|---|---|
| `GET /api/fragments?limit=20` | `{fragments: [{id, title, status, domain, captured, preview}], pending: <seed 数量>}`，按 `captured` 倒序。`preview` 为原文前 80 字符 |
| `POST /api/capture` | 请求 `{text}`，存 `source: desk`。返回 `{id, status: "seed", hints: [{id, title}]}`；`hints` 为原文里字面出现的已有节点标题或别名（长度 ≥ 2，最多 5 个，不调用模型）。空文本或超长返回 400 `{error}` |
| `GET /api/node/{id}` | 节点详情，见下。找不到返回 404 `{error}` |

`GET /api/node/{id}` 返回：

```json
{
  "id": "f-20261125-1", "kind": "fragment", "title": "…", "path": "05-碎片/….md",
  "status": "placed", "domain": "理学/数学", "captured": "…",
  "fragment": {"raw": "…", "draft": "…", "question": "…"},
  "from": {"course": "linear-algebra", "unit": "u2", "course_title": "线性代数", "title": "矩阵"},
  "branches": [{"id": "inverse-matrices", "title": "逆矩阵", "status": "active", "units_done": 1, "units_total": 3}],
  "md": "…",
  "links_out": [{"id": "inverse-matrix", "title": "逆矩阵", "kind": "concept", "why": "…"},
                {"title": "矩阵乘向量", "missing": true}],
  "links_in": [{"id": "…", "title": "…", "kind": "…", "why": "…"}]
}
```

- `fragment`、`from`、`branches` 只在碎片上有。`fragment` 无对应段时用空字符串。碎片的 `md` 为空字符串。
- `from` 未记录时为 `null`，未记录单元时 `unit` 为 `null`。`title` 是单元标题，`course_title` 是课程标题，无法解析的标题为 `null`。`branches` 列出以该碎片为起点的支线，没有关联时为 `[]`。
- 笔记的 `md` 是去掉 frontmatter 和第一行 `# 标题` 的正文，并做以下转换，前端直接按 Markdown（KaTeX）渲染：能解析的 `[[X|显示名]]` → `[显示名](node:<URL 编码的 id>)`；解析不到的 → 显示名纯文本；课本 PDF 双链 → 显示名纯文本；Obsidian 注释 `%%…%%` 删除；正文为空的段落（只有标题）保留标题。
- `links_out` 的顺序：碎片 `links` 在前，其余按出现顺序；`links_in` 按标题排序。

书桌节点页地址：`/#/node/<id>`（id 做 URL 编码）。

## 会话提示（hook）

- `prompt-submit`：有待归位碎片时，在现有提示后追加一段：数量、最多 5 条 `{id, preview}`，并说明「在不打断当前步骤的时机按 capture 流程调用 `nodes` 和 `place` 归位，再用一两句话告诉学习者每条连到了哪里」。没有时不输出这段。
- `session-start`：状态行里追加「待归位碎片：N」。
