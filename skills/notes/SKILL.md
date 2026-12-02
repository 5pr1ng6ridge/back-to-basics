---
name: notes
description: 维护 Obsidian 知识库笔记（概念与定理 / 方法与习题 / 衍生与拓展）：建笔记骨架、审阅学习者写的「我的理解」、评熟练度、给笔记配图（Mermaid 与静态 SVG）。单元结束后，或学习者说"整理笔记""帮我看看我写的理解"时使用。
---

# 笔记

笔记只用 `note_upsert` 写。**「我的理解」「我的解答」只由学习者写**；工具会拒绝修改它们，你也不要在别处替学习者写一份"参考理解"。

笔记库全库统一：同一个概念不论在哪门课、哪份材料里出现，都只有一篇笔记。`courses` 字段会自动记下来自哪些课程。

## 种类与用途

指定学科时，各种笔记统一归档到 `知识笔记/<门类>/<学科>/`。

| kind | 什么时候建 |
|---|---|
| `concept` / `definition` / `theorem` | 单元的 `concepts`；课本里加粗的定义与带名字的定理 |
| `method` | 一种可复用的做法（消元法、求逆的 Gauss–Jordan 法） |
| `exercise` | 典型题、错题 |
| `connection` / `extension` / `application` | 学习者问的支线问题、跨章节/跨学科的联系、应用 |

## 1. 建 / 更新骨架

对每个要写的概念：
1. `note_find(<概念名或 id>)` 查重，或 `concept_status(query=…)` 同时看笔记和它在各课程、各材料中的位置。已存在 → `note_get(id)`，在原有内容上补充，传 `expected_sha`。
2. `note_upsert(kind, id, title, fields, sections, cites)`：
   - `id`：与大纲 `concepts` 中一致的英文 slug；`title`：中文名（课本用语），同义词放 `fields.aliases`。
   - `sections`（按种类模板）：概念类写「一句话直觉」「形式定义」（定理写陈述）「最小例子与反例」「证明与推导」「用途」「我容易误解的点」「相关链接」。方法类写「适用场景」「步骤」「易错点」「典型题」。衍生类写「联系」「应用」「历史」「延伸阅读」。
   - 各类笔记给出「证明与推导」和「用途」，用具体例子说明条件和用途。`fields.domain` 如 `理学/数学`，碎片分支传 `fields.source_fragment` 以继承学科并留下 Obsidian 双链。已有笔记先读取再合并。
   - 内容简洁、准确，记号与课本一致；「相关链接」用 `[[笔记标题]]`，链接到前置概念和同单元概念。
   - `cites=[{sid, printed}]`：定义或定理所在的印刷页。默认与已有出处**合并**，可以来自不同材料；只有要整体替换时才传 `cites_mode="replace"`。
   - 同一概念在两份以上材料里出现、而记号或定义方式不同时，写一段「记号与材料对照」：表格列出材料、记号、定义方式或侧重点、引用页。例如 Strang 的 $\boldsymbol{v}\cdot\boldsymbol{w}$ 与数学物理方法里的 $\langle f,g\rangle$。
   - `fields.status`：新建为 `skeleton`；内容写完整后为 `drafted`。
3. `srs_add(id, types)`：概念 `["explain"]`；可计算的方法 `["apply"]`；需要记住的定义 / 定理 `["recall"]`。
4. 告诉学习者哪些笔记在等其写「我的理解」（列出标题）。

## 2. 审阅「我的理解」

学习者说写好了时：
1. `note_get(id)`，读「我的理解」。
2. 对照课本与定义，指出：错误、含糊、遗漏的条件、误用的术语。先肯定写对的部分，再给最多 3 条最重要的意见，以问题的形式引导（"如果 $A$ 不是方阵，你这句话还成立吗？"）。
3. 在对话中反馈，重要意见可用 `log_append` 留存。确认后更新 `fields.understanding` 和三维熟练度。
5. 达到理解要求时 `fields.status: "understood"`；学习者在复习中稳定答对后才是 `mastered`。

## 3. 衍生与拓展

对话里讲清楚的结论不要只留在对话里。学习者问出超出本节的问题，或者你看到一个有价值的联系（例如"消元 ↔ 高斯消去在数值计算中的稳定性"）：将已展开的结论整理成 `connection` 笔记，`fields.origin` 写 `my-question`（学习者提出）或 `ai-suggested`。

## 4. 笔记里的图

笔记在 Obsidian（电脑和 iPad）和书桌里都要能看，所以只用两种不需要插件的写法：

- **流程、结构、分类、因果**：在 `sections` 里直接写 ```` ```mermaid ```` 代码块（写法见 `teach/references/lesson-format.md`「流程图」）。
- **函数图、几何图、面积、柱状图**：`figure_save(figure, name)`。`figure` 与讲义里 `widget:figure` 是同一份 JSON；工具把它画成静态 SVG 存进学习库，返回 `embed`（形如 `![[图示/…svg]]`），把它放进笔记相应的小节，例如「一句话直觉」或「最小例子与反例」。
  - 静态图只画初始状态：滑块取 `value`，可拖动的点取 `at`。把最能说明问题的状态设为初始值，用 `caption` 写一句「看什么」。
  - 讲义里值得留下的图，用同一份 JSON 存一张，嵌进对应的概念笔记。
  - 同名图已存在且内容不同会报错：换个名字，或确认要替换时传 `overwrite=true`。
- 不要用需要 Obsidian 插件的写法（`functionplot`、`tikz` 等代码块），也不要外链网上的图片。

## 5. 结尾

课程地图和首页会自动更新。
