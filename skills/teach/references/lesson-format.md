# 讲义格式与组件目录

讲义是标准 Markdown（含 GFM 表格）+ KaTeX 数学，`lesson_save` 会校验。查看器实时渲染。

## 骨架

```markdown
# u2.3 利用矩阵进行消元

**目标**：能用消元矩阵 $E_{ij}$ 表示一步消元；能写出 $EA=U$。 · 课本 [§2.3 p.61–73](cite:strang-ila/61)

## 1 热身：矩阵乘向量的两种算法

……
```

- 一个 `# ` 标题（单元 id + 标题），之后每一步一个 `## ` 小节（步数和名称按节奏定，合并的步骤可以写成一个小节）。书签 `anchor` 和 `lesson_save(mode="section", section=…)` 用的都是 `## ` 后面的原文，所以同一篇讲义里 `## ` 标题不要重复。
- 小节内可用 `### `、列表、表格、引用块。**不要**在讲义里放答案键。

## 拓展框

补充、拓展、课本外内容、历史、证明细节、另一种看法，放进拓展框。默认折叠，学习者想看再点开，不打断主线。写法和 Obsidian 的 callout 一样，写进笔记也能显示：

```markdown
> [!extend]- 拓展：为什么叫「熵」
> 香农用 $H(p)=-\sum_i p_i\log_2 p_i$ 度量……（课本外补充）
>
> - 框里可以有列表、公式、图和题目组件。
> - **每一行都以 `>` 开头**，空行写成单独的 `>`，组件围栏的每一行也一样。
```

- `[!extend]-` 默认折叠；`[!extend]+` 默认展开；不带 `+`/`-` 就是不能折叠的框。
- 类型：`extend`（拓展，最常用）、`note`（补充）、`tip`（提示）、`warning`（注意、易错）、`example`（例）、`question`（想一想）、`success`（小结）。
- 标题写清楚里面是什么（「拓展：……」「易错：……」），标题里可以有公式。
- 学习者必须读、必须做的内容留在正文，不要藏进折叠框。

## 数学

- 行内 `$…$`，独立成行 `$$…$$`。**禁止** `\(…\)` 和 `\[…\]`（校验报错）。
- 矩阵：`\begin{bmatrix}1&2\\3&4\end{bmatrix}`；增广矩阵：`\left[\begin{array}{cc|c}1&2&5\\3&4&6\end{array}\right]`。
- 向量记号与课本一致（Strang 中译本印粗体：`\boldsymbol{v}`；转写稿里用的就是它）。
- 中文写在 `\text{…}` 里。美元金额写成"5 美元"，不要写 `$5`。
- 表格单元格里的数学式不要用 `|`，改用 `\vert` / `\mid`。

## 引用

`[§2.3 p.62](cite:<材料id>/<印刷页>)`——链接文字自由写（通常是节号+页码），地址里只放**印刷页码**。查看器渲染成页码小标签，点开后原书在右侧并排显示并滚到该页，学习者可以继续上下翻阅。不确定页码先 `text_search`。

材料 id 可以是学习库里的任何材料，不限本课程，例如在微积分讲义里引用 Strang 的点积定义。引用超出本单元 `pages` / `extra_sources` 时校验会给警告；确属跨材料对照时可以忽略，或把那几页补进大纲的 `extra_sources`。

## 组件

写成代码块，信息串 `widget:<类型>`，块体是**一个 JSON 对象**（双引号、无尾逗号、无注释）。JSON 字符串里的 TeX 反斜杠要写两次：`"\\frac{1}{2}"`。每个组件的 `id` 在本讲义内唯一（字母开头，如 `q1`、`p2a`）。字段的完整定义见 `harness/schemas/widgets/*.schema.json`。

**题目里的数学同样写成 `$…$`。** `prompt`、`reveal`、`choices[].text`、`title` 都按 Markdown + KaTeX 渲染，和正文一样校验。题干里的变量、向量、公式一律进公式：写 `"$c\\boldsymbol{v}+d\\boldsymbol{w}$"`、`"$\\|\\boldsymbol{v}\\|$"`、`"$\\cos\\theta$"`、`"$b_1,b_2$"`，不要写成纯文本 `cv+dw`、`||v||`、`cos(theta)`、`b_1`。`placeholder` 是输入框里的灰字，不渲染公式，只写输入格式提示（如 `"c, d"`）。

学习者在查看器里作答时：`numeric` / `expr` / `vector` / `matrix` 会实时显示公式预览（可输 `3/2`、`sqrt(2)`、`pi`，也可直接输 LaTeX）；`text` 题有公式工具栏，学习者写的 `$…$` 会预览渲染。取回的 `text` 作答里可能含 LaTeX 源码，按公式理解即可。

### predict——先预测，后揭晓

````markdown
```widget:predict
{"v":1,"id":"p1","prompt":"把第 1 个方程的 3 倍从第 2 个方程中减去之后，第 2 个方程里还剩几个未知数？","kind":"mcq",
 "choices":[{"id":"a","text":"两个"},{"id":"b","text":"一个"},{"id":"c","text":"零个"}],
 "reveal":"只剩 $y$。消元的目的就是让第 2 个方程**不含** $x$：$3x+2y=11$ 减去 $3(x-2y=1)$ 得 $8y=8$。"}
```
````

`kind`: `mcq`（需 `choices`）/ `numeric` / `text`。想自动判对错就在 keys 里给 `{"p1":{"kind":"predict","expected":"b"}}`；不给则记录为待看，由你在对话里回应。

### quiz——自测题（服务器用 SymPy 判）

````markdown
```widget:quiz
{"v":1,"id":"q1","prompt":"消元时用到的乘数 $\\ell_{21}$ 是多少？方程组：$2x+4y=2,\\ 4x+9y=8$。","kind":"numeric"}
```
````

`kind` 与 keys 中 `expected` 的写法：

| kind | 学习者输入 | keys 示例 |
|---|---|---|
| `numeric` | `3/2`、`1.5`、`\frac{3}{2}` | `{"kind":"numeric","expected":"2"}`（可加 `"tol":1e-6`） |
| `vector` | `1, -2` 或 `[1,-2]` | `{"kind":"vector","expected":["-1","2","2"]}` |
| `matrix` | 每行一行，空格或逗号分隔 | `{"kind":"matrix","expected":[["1","0"],["2","1"]]}` |
| `expr` | `x^2-1` | `{"kind":"expr","expected":"(x-1)*(x+1)","vars":["x"]}` |
| `mcq` | 单选/多选（`"multi":true`） | `{"kind":"mcq","expected":"b"}` 或 `["a","c"]` |
| `text` | 文字 | 不给 keys；你在对话里审 |

非 `text` 的 quiz **必须**在同一次 `lesson_save` 的 `keys` 里给出答案（`keys={"q1":{…}}`），否则校验报错。答案用 `math_compute` 算出来再填，不要心算。

### lincomb2d——列图 / 线性组合

````markdown
```widget:lincomb2d
{"v":1,"id":"lc1","title":"调 c 和 d，让 cv + dw 到达 b",
 "vectors":[{"name":"\\boldsymbol{v}","value":[1,1]},{"name":"\\boldsymbol{w}","value":[2,-1]}],
 "coeffs":[{"name":"c","min":-3,"max":3,"step":0.5,"value":1},{"name":"d","min":-3,"max":3,"step":0.5,"value":0}],
 "target":[4,1],"showSpan":false,"range":5,"submit":true}
```
````

1–3 个二维向量；`target` 可选；`submit: true` 时命中目标会提交系数（kind `vector`），可在 keys 中给 `{"lc1":{"kind":"vector","expected":["2","1"]}}`。确保目标可以用滑块步长精确到达。

### rowreduce——消元步进器（学习者自己选每一步）

````markdown
```widget:rowreduce
{"v":1,"id":"el1","title":"把 [A | b] 化为上三角",
 "A":[[2,4,-2],[4,9,-3],[-2,-3,7]],"b":[2,8,10],
 "goal":"upper","allow":["eliminate","swap"],"showMultipliers":true,"submit":true}
```
````

组件用精确分数计算，记录每步的乘数 $\ell_{ij}$。`goal`: `upper` / `rref`；`allow` 可含 `scale`。提交结果不自动判（kind `elimination`，待看）：用 `attempts_pending` 取回操作序列，对照 `math_compute("elim", A, b)` 在对话里点评。

### figure——通用图（函数、几何、面积、柱状图，可加滑块和可拖动的点）

````markdown
```widget:figure
{"v":1,"id":"f1","title":"$y=a\\sin(bx)$：$b$ 变大，周期怎样变？","x":[-6.5,6.5],"y":[-3,3],
 "params":[{"name":"a","min":0,"max":2.5,"step":0.1,"value":1},{"name":"b","min":0.5,"max":3,"step":0.1,"value":1}],
 "readouts":[{"label":"\\text{周期}\\;2\\pi/b","value":"2*pi/b","digits":2}],
 "items":[{"type":"function","y":"a*sin(b*x)","label":"y"},
          {"type":"function","y":"a","style":"dashed","color":"muted"},
          {"type":"point","at":["pi/(2*b)","a"],"label":"\\text{峰}","color":"red"}],
 "caption":"虚线是振幅 $a$。"}
```
````

- `x`、`y`：可见范围 `[min, max]`。画圆、角度、向量等几何图时加 `"equal":true`（两轴单位长度相同）。`grid`/`axes` 可关，`height` 160–560（默认 320）。
- `items`（最多 40 个）：`function`（`y` 是 x 的表达式，可选 `domain`、`labelAt`）、`parametric`（`x`、`y` 是 t 的表达式，`t` 范围）、`area`（`top`、`bottom` 之间、`x` 范围内着色）、`bars`（`data` 为 `[x, 高度]`）、`point`、`vector`（`from` 默认原点）、`segment`、`line`（过两点的直线）、`circle`（`center`、`r`，`fill`）、`polygon`、`text`（`at`、`tex`）。
- 颜色 `color`：`blue` `red` `green` `orange` `ink` `accent` `muted`；`style`：`solid` / `dashed`。`label` / `tex` 是**不带 `$`** 的 TeX，例如 `"\\boldsymbol{v}"`。
- **任何坐标、半径、范围都可以写成表达式字符串**，里面能用：滑块名（`params[].name`，最多 4 个）、可拖动点的坐标 `P.x` / `P.y`、常数 `pi` `e`、函数 `sin cos tan asin acos atan atan2 sinh cosh tanh exp ln log10 log2 sqrt abs floor ceil sign min max mod`。乘号不能省（`2*x`，不是 `2x`）；乘方用 `^`；没有 `log`，写 `ln` / `log10` / `log2`。语法见 `harness/schemas/widgets/figure-expr.md`。
- 可拖动的点：`{"type":"point","id":"A","at":[-2,0],"movable":true}`，`at` 必须是数字。别的元素用 `A.x`、`A.y` 跟着它动，例如以 AB 为直径的圆：`"center":["(A.x+B.x)/2","(A.y+B.y)/2"],"r":"sqrt((A.x-B.x)^2+(A.y-B.y)^2)/2"`。
- `readouts`（最多 4 个）：实时显示的数值，`label` 是 TeX、`value` 是表达式、`digits` 默认 3。
- 学习者拖动后可以点「复原」回到初始状态。这个组件**不提交作答**：要学习者给出结论，就在它后面接一道 `predict` 或 `quiz`。
- 值无定义（除以 0、负数开方）的地方不画，曲线会在渐近线处自动断开，不是错误。
- 校验会拦下：未知名称、省略乘号、括号不配对、可拖动的点缺 `id`、滑块的 `min ≤ value ≤ max` 不成立。

## 流程图（Mermaid）

流程、步骤、分类、因果和概念之间的结构，用 Mermaid 代码块画。书桌和 Obsidian 都能显示，写法相同：

````markdown
```mermaid
flowchart LR
  A[新点 p] --> B{p 在当前圆内?}
  B -- 是 --> C[圆不变]
  B -- 否 --> D[p 一定在新圆的边界上]
```
````

- 常用：`flowchart LR` / `TD`、`sequenceDiagram`、`stateDiagram-v2`、`mindmap`。节点文字含括号、引号等符号时用 `A["f(x) 的值"]` 包起来。
- Mermaid 里不渲染公式：数学关系用 `figure`，或者把公式写在正文里。
- 一张图不超过十几个节点；太大就拆成两张。

## 作答记录

**对话里的作答也要记到讲义的题上。** 学习者在对话里回答了讲义里的题，用 `attempt_record(unit, item=<组件 id>, …)` 记录，答案和你的判定、点评（`detail`）就显示在那道题下面，标着「导师审阅 · 在对话里作答」。题目只写在正文里时，先把它改成组件再记录，例如用 section 模式把「你觉得为什么不能再短？」换成：

````markdown
```widget:quiz
{"v":1,"id":"why-short","prompt":"你觉得为什么不能再短？","kind":"text"}
```
````

然后 `attempt_record(unit, item="why-short", kind="text", answer=<学习者原话>, verdict="correct", detail="……")`。

查看器会保存每题最近的提交和判定。学习者重新打开讲义时，答案、判定和提交次数都会恢复；你在对话里用 `attempt_record` 记下的审阅判定会显示为「导师审阅」。所以不要靠改组件 `id` 来让学习者重做：要重练就加一道新题，用新的 id。

## 常见错误（校验会拦下来）

- `\(…\)`、`\[…\]` 定界符；`$$` 没闭合。
- JSON：单引号、尾逗号、注释、TeX 反斜杠没有写两次、字符串里的换行（用 `\n`）。
- quiz 缺 keys；组件 id 重复；引用的印刷页不存在。
- 在正文里写了答案（不会报错，但违背教学原则）。
