---
name: outline
description: 为课程生成或修订学习大纲：先建材料地图（每节讲哪些概念），再查学习者已有的掌握证据，按概念依赖而不是章节顺序编排单元，可跨多份材料取页，最后检查覆盖。新课导入后、学习者想调整路线、或材料不按严格章节顺序 / 与已学内容重叠时使用。
---

# 生成 / 修订课程大纲

大纲是学习计划，不是目录的复印件。它决定颗粒度、顺序、每单元讲多深。**先给学习者审阅，同意后才保存。**

## 0. 确认课程

`course_get`。学习库有多门课时，确认本次对话要规划的是哪一门（`course_list`，`course_open(course=…)`）。已有大纲时用 `outline_get` 读出来在其上修改：**已开始或已完成的单元 id 不能改**。

## 1. 收集信息

- 每份材料：`source_toc(sid)`（章、节、PDF 页、印刷页）。用别的课程已导入的材料时先 `source_list`，需要就 `source_attach(sid)`。
- 问学习者：目标（打基础 / 应试 / 为后续课程准备 / 只取某几个专题）、每次大约学多久、对哪些内容已有把握。默认从头开始。

## 2. 材料地图

每份要规划的材料都需要一份地图：每一节讲哪些概念、假定哪些概念。先 `material_map_get(sid)`，已有就复用和补充。

- 按目录逐节写：`id`（节号）、`title`、`printed: [起, 止]`（没有印刷页码的部分用 `pdf: [起, 止]`）、`kind`、`concepts`、`uses`。
  - `kind`：`core` 主线、`example` 例题、`application` 应用、`exercise` 习题、`review` 复习回顾、`appendix` 附录、`aside` 选读 / 历史注记。
  - `concepts` 写本节**引入**的概念，`uses` 写本节**假定**已懂的概念。
- 判断内容时，用 `page_text(sid, pdf=…, layer="ocr")` 读节首和小结，中文 OCR 可用，公式不可靠。只读需要的页，不要通读全书。没有文字层的扫描件依据转写过的目录页；需要确认某节内容时，转写该节的第一页。
- **概念 id 全库统一**：先 `concept_status(query=<中文名>)` 或 `note_find` 查，已有就沿用（例如 Strang 里建过 `dot-product`，微积分或数学物理里讲内积时用同一个 id）。新概念用稳定的英文短横线 slug。
- 大部头只细化本次要规划的部分，其余按章写一条粗粒度条目。
- `material_map_save(sid, yaml_text)`，有 `errors` 就修正后重存，`warnings`（如页码区间重叠）判断是否合理。

## 3. 查已有掌握的证据

`concept_status(concepts=[本次规划涉及的全部概念])`。逐个看：

- `note`：有没有笔记、`status`、`understand/compute/prove`。
- `srs`：复习卡片的稳定度（stability，天）、复习次数、遗忘次数（lapses）。
- `units`：在哪门课的哪个单元学过、状态。
- `evidence`：这些单元里作答的对错统计。

据此把每个概念归入三类：

| 类别 | 证据 | 单元处理 |
|---|---|---|
| 未学 | 没有笔记，也没有相关单元 | `learn` |
| 学过但证据弱 | 有笔记或单元已完成，但熟练度低、没复习过、或作答错误多 | `check`（先诊断），或 `bridge` |
| 证据充分 | 笔记 `understood`/`mastered`，复习稳定，作答正确 | `bridge`；学习者确认后才可 `skip` |

**有笔记不等于学会。** 只要证据不足，就按"学过但证据弱"处理。跳过任何内容都要学习者点头。学习者自述已经会了，就用 `check` 单元验证，不要直接跳过。

## 4. 编排单元

按**概念依赖**排序：一个单元的 `uses` 应已在前面的单元，或在已有掌握证据的概念里。目录顺序只是参考。

- 一个单元约等于一次 45–90 分钟的学习。`id` 用 `u` 加节号，如 `u2.3`；一节拆开时用 `u2.2a`、`u2.2b`，合并多节时用首节号。
- `pages: {sid, printed: [起, 止]}` 放主材料。印刷页码可以是带卷前缀的字符串（`["2-45", "2-60"]`）；没有可用页码时写 `pdf: [起, 止]`。**另一份材料讲同一件事时**，用 `extra_sources: [{sid, printed}]` 并入同一单元，不要另开重复单元。主材料决定本单元沿用谁的记号。
- `example` / `application` 节并入讲授其概念的单元，`exercise` 节的题写进对应单元的 `exercises`。`aside` 默认不排，记在 `skipped` 里注明「选读」。
- `mode`：
  - `learn`：完整的九步教学。
  - `bridge`：核心已懂，只讲新材料的记号差异、新视角、新用法。例如数学物理方法里的施图姆–刘维尔问题，接到 Strang 学过的对称矩阵特征值。
  - `check`：先做诊断题，通过就记为完成，不通过就转为 `learn` 或 `bridge`。
  - `skip`：不讲，`skip_reason` 写明依据，例如「Strang u1.2 已学，复习稳定」。`skip` 单元视为满足前置。
- `requires_concepts`：需要但来自**别的课程**的概念 id，开讲前用 `concept_status` 检查，不锁单元。`related: [{course, unit}]` 记录跨课程联系。
- `prereqs`：同一课程内真正依赖的单元，不要机械地写上一单元。
- `objectives`：2–4 条，用「能……」开头，可检验。`bridge` 单元写清新增的能力，例如「能把 $\langle f,g\rangle=\int fg$ 与向量点积对应起来」。
- `concepts`、`exercises`（4–8 道，`{ref, printed, kind, difficulty}`）、`widgets`、`est_minutes` 的写法同前：`concepts` 用地图里的 id。
- 不讲的节写进大纲顶层 `skipped: [{sid, section, reason}]`。

**不按严格章节顺序的材料**（数学物理方法、习题集、讲义合集）：各章往往是并列专题，相互依赖藏在概念里，例如分离变量依赖傅里叶级数和特征值问题。先按地图的 `uses` 画出依赖，再选一条主线，把与已学课程重叠的部分标成 `bridge` 或 `check`。

## 5. 覆盖检查

`outline_save(yaml_text)`，有错误就修正后重存。然后 `outline_coverage()`：

- `unassigned`：既没进任何单元也没写进 `skipped` 的节，逐条决定排进单元还是跳过。
- `no_map`：大纲引用了但还没有地图的材料，补地图，或说明只取其中几页。

覆盖检查通过后再给学习者看最终版。

## 6. 审阅与保存

1. 每单元一行给学习者看：id、标题、模式、页码（含跨材料来源）、目标摘要、前置。`bridge`、`check`、`skip` 单元附一句证据。
2. 按反馈修改，直到学习者满意，然后保存。
3. `moc_regen` 生成课程地图，`home_update` 更新主页。
4. 建议从第一个就绪单元开始上课（`teach`）。
