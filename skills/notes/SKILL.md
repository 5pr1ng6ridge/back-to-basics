---
name: notes
description: 维护 Obsidian 知识库笔记（概念与定理 / 方法与习题 / 衍生与拓展）：建笔记骨架、审阅学习者写的「我的理解」、评熟练度、更新课程地图与主页。单元结束后，或学习者说"整理笔记""帮我看看我写的理解"时使用。
---

# 笔记

笔记只用 `note_upsert` 写。**「我的理解」「我的解答」只由学习者写**；工具会拒绝修改它们，你也不要在别处替学习者写一份"参考理解"。

笔记库全库统一：同一个概念不论在哪门课、哪份材料里出现，都只有一篇笔记。`courses` 字段会自动记下来自哪些课程。

## 种类与用途

| kind | 目录 | 什么时候建 |
|---|---|---|
| `concept` / `definition` / `theorem` | 10-概念与定理 | 单元的 `concepts`；课本里加粗的定义与带名字的定理 |
| `method` | 20-方法与习题 | 一种可复用的做法（消元法、求逆的 Gauss–Jordan 法） |
| `exercise` | 20-方法与习题 | 典型题、错题 |
| `connection` / `extension` / `application` | 30-衍生与拓展 | 学习者问的支线问题、跨章节/跨学科的联系、应用 |

## 1. 建 / 更新骨架

对每个要写的概念：
1. `note_find(<概念名或 id>)` 查重，或 `concept_status(query=…)` 同时看笔记和它在各课程、各材料中的位置。已存在 → `note_get(id)`，在原有内容上补充，传 `expected_sha`。
2. `note_upsert(kind, id, title, fields, sections, cites)`：
   - `id`：与大纲 `concepts` 中一致的英文 slug；`title`：中文名（课本用语），同义词放 `fields.aliases`。
   - `sections`（按种类模板）：概念类写「一句话直觉」「形式定义」（定理写陈述）「最小例子与反例」「证明要点」（定理）「我容易误解的点」「相关链接」。方法类写「适用场景」「步骤」「易错点」「典型题」。衍生类写「联系」「应用」「历史」「延伸阅读」。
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
3. 把意见写进「AI 审阅」段，设 `fields.understanding: "reviewed"`。`note_upsert` 会整段替换传入的 section，所以要把原有的审阅内容放在前面、新意见以 `### YYYY-MM-DD` 开头接在后面一起传入，不要丢掉以前的审阅。
4. 给出熟练度建议 `understand / compute / prove`（0–5），在「AI 审阅」里写一句理由；学习者不同意就按学习者的改。
5. 达到理解要求时 `fields.status: "understood"`；学习者在复习中稳定答对后才是 `mastered`。

## 3. 衍生与拓展

学习者问出超出本节的问题，或者你看到一个有价值的联系（例如"消元 ↔ 高斯消去在数值计算中的稳定性"）：简短回答后问是否记一篇 `connection` 笔记，`fields.origin` 写 `my-question`（学习者提出）或 `ai-suggested`。

## 4. 结尾

`moc_regen` 更新课程地图，`home_update` 更新主页。
