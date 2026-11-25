---
name: transcribe
description: 把课本扫描页转写成 Markdown + LaTeX（按单元懒转写，交给 page-transcriber 子 agent 读图）。teach 发现所需页面缺转写时调用，或学习者要求转写某些页时使用。
---

# 转写课本页面

扫描件的文字层里公式不可用，所以上课用到的页面要用视觉模型重新转写一遍。**按需转写**：只转当前单元用到的页，省额度。

## 1. 找出缺哪些页

`transcript_status(sid, printed_from, printed_to)`（范围取单元的 `pages.printed`，可向后多带 1–2 页以覆盖跨页的例题和习题）。把缺失的印刷页用 `page_resolve` 换成 PDF 页码。

## 2. 分批交给子 agent

- 每批 **4–6 页**（连续的页放一批）。
- **Claude Code**：用 Task / Agent 工具启动 `page-transcriber` 子 agent，一批一个，最多同时 3 个。给它的提示只需要：材料 id、这一批的 PDF 页码列表。它会自己调 `page_image` 读图、`transcript_save` 保存，只回报一行一页的摘要。
- **没有子 agent 的环境（如 Codex、Memoh 自带 agent）**：自己逐页做：`page_image(sid, pdf=…)` 拿图片路径 → 用读图工具（Codex 为 `view_image`，Memoh 为 `read`）打开 → 按 `page-transcriber` 的规则转写 → `transcript_save`。每批之后简短汇报，避免上下文膨胀；页数多时提醒学习者可以分几次做。
- 主对话**不要**亲自打开整页图片，除非学习者要求对照原图核对某一处。

## 3. 收尾

- 再调一次 `transcript_status` 确认全部完成。
- 汇总子 agent 报告里的 `⟦?⟧`（看不清的字）：数量少就告诉学习者具体位置，请其对照纸书或原图确认；需要修正时用 `page_text` 读出、修改后 `transcript_save` 覆盖。
- 转写稿状态是 `draft`。上课时如果发现转写错误，修正后重存，并告诉学习者。
