# back_to_basics · 学习书桌

用 AI 导师系统地自学理科：把课本 PDF 导入一个 Obsidian 学习库，排课程大纲，按步骤写讲义，讲义里引用原书页码、出题、画图；没有课本时，也可以围绕一个问题开一条「支线」。学到的东西沉淀成 **概念与定理 / 方法与习题 / 衍生与拓展** 笔记，按间隔重复复习。

**AI 管后勤，人做认知工作。** 推导、做题和解综合题由学习者完成。工具保护笔记中的「我的理解」「我的解答」，AI 只能在审阅区反馈。课程完成标记表示推进到了哪里，不等于已经掌握。

导师是你自己的 Claude Code（也可以用 Codex，见下文）。本项目提供插件、MCP 服务器和一个本地网页「学习书桌」，不调用任何模型，也不接触你的登录凭证。

## 能做什么

- **课本课程**：导入 PDF，校准页码，排大纲；讲义里点「§2.5 p.88」这样的引用，原书在旁边打开到那一页。
- **支线**：没有课本，只有一个问题（比如「为什么 1/2 + 1/4 + … 等于 1」），Claude 先排 3–5 站，确认后一站一站讲。
- **讲义里能动手**：选择题、填空、文字题、预测后揭晓、可拖动滑块和点的函数图、几何图、流程图（Mermaid）。计算题用精确有理数和 SymPy 判，文字题由 Claude 审阅。
- **书桌侧边栏里的 Claude**：在书桌任何一页问它，它看得到你正在读的讲义、原书页和选中的文字。讲义末尾点「继续」，它会先看你交的答案，再接着讲。也可以在原书页或图上圈一块直接问它，以前的对话随时能翻回去接着聊。
- **两种授课模式**：「互动」一步一停、边讲边答；「讲座」一次讲完一个单元，最后留几道综合思考题。提示词都能在书桌「设置」里改，也能自己加模式。
- **笔记与复习**：概念笔记、随手记的碎片、知识图谱、FSRS 复习卡片，全部是学习库里的 Markdown 文件，用 Obsidian 打开即可。
- **iPad**：书桌可以对局域网或 Tailscale 开放，iPad 配对后在 Safari 里上课。

## 准备

- [Claude Code](https://docs.claude.com/en/docs/claude-code)，已登录（订阅或 API 都可以）。需要 2.1.303 或更新的版本。
- [uv](https://docs.astral.sh/uv/)（装 Python 3.13 和服务器）。
- [Node.js](https://nodejs.org/) 20 或更新的版本（只在安装时构建书桌网页用）。
- [Obsidian](https://obsidian.md/)，可选，用来看和改笔记。

已验证：Windows 11、Fedora Linux。macOS 应该可以用，但还没有人试过。

## 快速上手

### 1. 安装

```bash
git clone https://github.com/5pr1ng6ridge/back-to-basics.git
cd back-to-basics
uv tool install --python 3.13 -e server
npm --prefix viewer ci
npm --prefix viewer run build
```

装完会多出 `study-desk`、`study-mcp`、`study-hook` 三个命令。如果 uv 提示 PATH 没配置，照它的提示执行一次，再重开终端。安装是 editable 的，**克隆下来的这个文件夹要一直留着**；以后 `git pull` 之后重新执行最后两条命令即可更新书桌网页。

### 2. 建一个学习库

学习库就是一个普通文件夹，建议新建一个空的。在这个文件夹里注册插件（把路径换成上一步克隆的位置）：

```bash
mkdir 我的学习库
cd 我的学习库
claude plugin marketplace add "/path/to/back-to-basics" --scope local
claude plugin install study@back-to-basics --scope local
```

插件只在这个文件夹里启用，也不会放宽 Claude Code 的权限。确认装好了：`claude mcp list` 里应该有 `plugin:study:study … Connected`。

### 3. 开始第一课

在学习库文件夹里启动 `claude`。第一次会问是否信任这个文件夹，选信任，插件的 hook 才会运行。然后直接说想学什么，例如：

- 「建一个学习库。我想弄明白为什么 1/2 + 1/4 + 1/8 + … 正好等于 1，开一条支线。」
- 「建一个学习库，导入这本书：/path/to/课本.pdf」

Claude 会初始化学习库，先给出大纲或站点等你确认，再写第一节讲义，并给出书桌地址（形如 `http://127.0.0.1:4715/`）。在浏览器里打开就能读讲义、作答。之后可以一直在书桌里学：答完题点讲义末尾的「继续」，或者点右下角「问 Claude」。

### 4. 以后打开书桌

```bash
cd 我的学习库
study-desk
```

或者在任何地方运行 `study-desk /path/to/我的学习库`。它会启动书桌并打开浏览器；关闭窗口或按 Ctrl+C 即停止。同一学习库已有书桌在运行时直接复用。Windows 上想双击打开，可以在学习库里建一个 `打开学习书桌.cmd`，内容是 `study-desk "%~dp0." || pause`（出错时窗口会停住，方便看提示）。

想用 Obsidian 看笔记：「打开文件夹作为仓库」，选同一个学习库文件夹。

## 日常使用

也可以在终端的 Claude Code 里用斜杠命令：

1. `/study:course-init` 导入教材、开课；`/study:track` 围绕一个问题开支线。
2. `/study:outline` 生成并调整大纲，`/study:teach` 开始或继续上课。
3. `/study:practice` 做题，`/study:notes` 整理笔记，`/study:review` 复习，`/study:wrap` 收尾。
4. 「记一下：……」存一条碎片（`/study:capture`）。

讲义按学习进度逐步追加。重新打开讲义时，以前的答案、判定和老师的审阅都在原题下。点讲义里的页码引用，原书在右侧并排打开并定位到该页，可以连续翻阅、跳页、缩放、拖动分隔条调整宽度；窄屏时改为抽屉。「跟随」打开时，Claude 写到哪里，页面就跟到哪里；关掉就可以自由阅读。服务器断线后会自动重连并刷新。

在书桌里点「检查」后作答当场保存。用终端的 Claude Code 上课时，回到对话发一条消息，老师会通过提示取回你在网页上交的答案；网页提交本身不会让 Claude 开始回复。书桌里的「继续」和侧边栏则会直接开始一轮。

## 书桌侧边栏里的 Claude

书桌每一页右下角都有「问 Claude」。它打开的是书桌在学习库目录里托管的一个 Claude Code 会话（插件、技能、hook 与终端里相同）。每条消息会附带当前讲义、原书栏的页码和选中的文字；回答里的笔记和页码可以直接点开。

- **「继续」**：讲义末尾的按钮。答案打好了但还没点「检查」也没关系，会先交上。手机上点了不会弹出侧栏挡住讲义，按钮上显示进度。
- **授课模式**：每门课单独选，在「继续」旁边和课程目录里。「互动」是默认的讲法；「讲座」中间不出题，讲完整个单元，最后留 3–5 道综合思考题，每题有答题框，答不答随你。
- **设置**：首页右上角「设置」。主提示词（所有课程都遵守的守则）和各模式的提示词都可以改，也可以新增模式、恢复默认、选默认模式。默认版在本仓库的 `prompts/`，你的修改存在学习库的 `.study/teaching.json`。侧边栏里下一条消息就按新提示词讲；终端里的 Claude Code 要新开会话。
- **自动执行（默认）**：Claude 读写文件、运行命令不逐次询问（Claude Code 的 bypassPermissions）。侧边栏底部的开关可以切成「逐次询问」，之后需要授权的操作会在侧边栏弹出「允许 / 拒绝」；选择记在本机的 `.claude/desk-chat.json`。两种模式下，hook 对 `.study/` 的保护都照常生效。
- **圈一块问 Claude**：点侧边栏底部或原书栏顶上的圈选按钮，在原书页、讲义里的图或流程图上按住拖动画一圈，圈中的部分截成图片放进消息框（最多 4 张），补一句话或者直接发送。图片存在本机的 `.claude/desk-images/`。
- **历史对话**：「⋯」→「历史对话」列出这个学习库以前的对话（侧边栏里的和终端里的都有），点一段就显示原来的消息并接着聊。「新对话」不再需要确认，旧的那段随时能回去。
- **公式快捷栏**：文字答题框上方有一排公式按钮，侧边栏里点 Σ 打开同一排。每门课可以有自己的一套：Claude 建课时按课程内容挑，也可以在「设置 → 公式快捷栏」里增删，或者让 Claude 重新挑。在 iPad 和手机上，这排按钮在输入时贴在键盘正上方。
- **终端接着聊**：「⋯」→「终端」显示 `claude --resume <id>`，书桌会先松开自己的进程。
- **iPad / 局域网**：书桌对局域网开放（`study-desk --lan`，或在 `.study/vault.yaml` 设 `viewer.host: 0.0.0.0`）后，iPad 用启动时打印的局域网地址打开书桌。侧边栏能在电脑上运行命令，所以每台设备第一次用都要配对：在电脑的侧边栏点「⋯」→「设备」→「配对新设备」，把 6 位码（5 分钟内有效，输错 5 次作废）填进 iPad 的侧边栏。配对过的设备记在本机的 `.claude/desk-devices.json`（只存令牌的哈希），随时可以在「设备」里移除。只接受局域网和 Tailscale 地址；带反向代理转发头的请求一律拒绝。局域网地址和 Tailscale 地址要分别配对。

## 多门课程与支线

一个学习库可以同时有多门课程。课本材料放在全库共享的材料库里（`.study/library/`），多门课可以引用同一本书；讲义、大纲、进度和作答按课程分开；笔记库和复习卡片全库统一，同一概念只有一篇笔记。

- **每个对话绑定一门课。** 会话开始的提示列出各门课停在哪里；`course_open(course=…)` 只切换当前对话，两个对话可以同时上两门课。
- **一个学习库一个书桌。** 首页 `http://127.0.0.1:<端口>/` 列出所有课程，课程页在 `/c/<课程 id>/`。端口由学习库路径决定，也可以在 `.study/vault.yaml` 的 `viewer.port` 指定。
- **支线**（`/study:track`）：一门可以没有课本的课程（`kind: track`），从一条碎片、某个课程单元或一个问题出发，有目标和边学边加的站（先排 3–5 站）。每站和课程单元一样有讲义、作答和书签，可以引用库里任何材料；以后挂上课本就能升格成正式课程。
- **碎片**也收「以后再问」的问题：上课时冒出、暂不展开的问题用 `capture(text, course, unit)` 存成碎片，碎片记下它从哪里来。
- **乱序或重叠的材料**（`/study:outline`）：先建材料地图（每节讲哪些概念），再用 `concept_status` 查已有的掌握证据，按概念依赖编排；单元可以跨材料取页，并标注新学 / 衔接 / 诊断 / 跳过。`outline_coverage` 检查有没有漏排的节。
- **多卷合订、页码重排的书** 用带前缀的页码（引用写成 `cite:<材料>/2-45`）；没有文字层的扫描件从页面图像读目录和页码。

旧版学习库（材料存放在单个课程下、有「自由探索」课程或问题箱）用 `vault_upgrade` 升级：先自动备份 `.study` 到 `.study-backup/`，再迁移，保留原端口。

## 随手记与节点

课程是一条线，节点是一张网。概念笔记和随手存下的**碎片**都是节点，通过双链、前置关系和碎片的连线互相连接。格式与接口见 [docs/NODES.md](docs/NODES.md)。

- **存**：书桌首页的「随手贴」输入框（Ctrl+Enter 也能存），或在对话里说「记一下：……」。碎片写进 `灵感碎片/`，原文逐字保存。
- **归位**：由对话里的 AI 完成（书桌服务不调用模型）。它给碎片起标题、归到一个领域（《学科目录》14 个门类，可细到一级学科，如 `理学/数学`）、连上 0–3 个已有节点并各写一句理由，再写一份理解草稿和一个问题。书桌里存下的碎片，会在下次对话时由会话提示交给 AI。
- **看**：书桌节点页 `/#/node/<id>` 显示内容和「连到」「被谁连到」，点哪个就跳到哪个。笔记里的双链在书桌中可点。
- **发芽**：在 Obsidian 里把「理解（草稿）」改成自己的话，状态就变成「发芽」，之后 AI 重新归位也不会覆盖它。

随手记用到的 MCP 工具是 `capture`、`place`、`nodes`，流程见 `skills/capture/SKILL.md`。

### 知识图谱和学科笔记

从书桌首页进入「图谱」即可查看整库。前置知识排在左侧，课程大纲和笔记出处为其余笔记提供顺序。颜色区分课程和学科，跨线节点混合相邻的颜色。点击节点、搜索、筛选只改变高亮。滚轮、双指或加减按钮可缩放，拖动画布可平移，「适配全图」可复位。下方「拓展方向」列出隔一个节点能连到的笔记，以及经过的中间节点。已同步并打开同名库的设备上可从笔记页跳到 Obsidian。

在学习对话里展开碎片时，导师用 `note_upsert` 的 `fields.source_fragment` 关联原碎片，将结论、证明与推导和用途写进 `知识笔记/<门类>/<学科>/`。`fields.domain` 可指定分支所属学科。

## 学习库里有什么

```text
学习首页.md  AGENTS.md  CLAUDE.md
灵感碎片/
知识笔记/<门类>/<学科>/
图示/                   # 讲义里的图导出的 SVG，笔记可以嵌入
课程路线/<课程>/MOC.md
学习日志/
来源/<材料id>.pdf
.study/                 # 机器状态、讲义与答案键；由工具维护，hook 不许 AI 直接改
```

课程地图（MOC）和学习首页由工具在进度、笔记、支线或复习卡片变化时自动重写。学习库自带 `.gitignore`，排除课本 PDF 和渲染缓存，可以放进自己的私有 Git 仓库同步。

计算题使用精确有理数和 SymPy 核验。表达式的有限抽样只能寻找反例，无法证明恒等；无法确定时返回 `pending`，由导师检查定义域、条件和推导。证明题、文字题和消元步骤也需要导师审阅。答案键不由 HTTP 接口下发；预测组件的揭晓文字是讲义的一部分，可以在提交预测后查看。

## 组成

| 部分 | 位置 | 作用 |
|---|---|---|
| Claude Code 插件 | `.claude-plugin/`、`skills/`、`agents/`、`hooks/` | 10 个 skills（含支线、随手记）、转写子 agent、多课程书签、提交提示与待归位碎片提示 |
| MCP 服务器 | `server/` | 44 个工具；共享材料库、多课程与支线、材料地图与掌握证据、页码、转写稿、进度、判题、笔记、FSRS、碎片与节点图、授课模式；同进程托管书桌 |
| 学习书桌 | `viewer/` | 课程首页、讲义（Markdown、KaTeX、Mermaid、Obsidian callout）、原书并排；预测、自测、函数与几何图、线性组合、消元步进器；「继续」、授课模式、设置页；侧边栏 Claude；SSE 实时更新 |
| 默认提示词 | `prompts/` | 主提示词和授课模式（互动、讲座）；个人修改存在学习库里 |
| 学习库模板 | `templates/vault/` | 导师守则、目录结构、主页 |
| Schema | `schemas/` | Python 与书桌共享的状态和组件格式 |

## Codex

核心协议和教学文件不依赖 Claude。Codex 的配置入口：

```bash
codex mcp add study -- study-mcp
```

把每个 `skills/<名称>` 目录链接或复制到学习库 `.agents/skills/<名称>`；保留库根目录的 `AGENTS.md`。Windows 可用目录联接。书桌侧边栏只支持 Claude Code。

Codex 的 hook 输入输出与 Claude Code 相同，`study-hook` 两边通用：`session-start`、`prompt-submit`、`session-end` 原样接入；`guard` 同时识别 Codex 的 `apply_patch` 补丁（含经 Bash 调用的补丁）。Codex 要求先在 `/hooks` 里信任项目或用户 hooks；无法交互信任的环境（如 Memoh）用 `requirements.toml` 托管。没有转写子 agent，宿主顺序读取页面图片。

2026 年 10 月曾在 Memoh 云端工作区（Debian 13、Codex 0.164）实测，当时版本的工具、skills、会话开始提示、`apply_patch` 拦截、回合结束同步和书桌都可用。Memoh 自带的 agent 也可以当导师：`study-hook memoh` 接 Memoh 自己的 hook 协议，每轮注入守则和学习状态、拦截 `.study/` 写入、回合结束同步。部署方式、两种导师的差异与 git 笔记同步（`study-sync`）见 [deploy/memoh/README.md](deploy/memoh/README.md)。

## 开发与验证

后端测试和书桌测试：

```bash
uv run --directory server pytest
```

```bash
npm --prefix viewer test
```

端到端冒烟测试通过 MCP 驱动真实的服务器：导入一本 PDF、存大纲和讲义、判题、笔记、复习和 hook。它会写入**模拟学习数据**，必须用一个单独的空目录。脚本里的页码检查针对作者用的那本扫描件，换别的 PDF 时这几项会失败：

```bash
uv run --directory server python ../scripts/e2e_smoke.py "/path/to/课本.pdf" "/path/to/empty-test-vault"
```

浏览器冒烟测试用本机 Microsoft Edge（无头），对学习库**副本**运行（脚本只接受系统临时目录下的库）：先把库复制到临时目录、在副本的 `vault.yaml` 改用另一个端口并启动 `scripts/serve_viewer.py`，再运行：

```bash
npm --prefix viewer run test:browser -- --vault "<临时副本>" --url http://127.0.0.1:4790
```

单独启动书桌服务（不打开浏览器、不复用已有服务）：

```bash
uv run --directory server python ../scripts/serve_viewer.py "/path/to/vault" --lan
```

改了 skill 或 hook 后要新开 Claude Code 会话；改了书桌源码要重新 `npm --prefix viewer run build`；Python 依赖变了要重新 `uv tool install`。`viewer/node_modules` 只带安装时所在系统的原生模块，换了系统先重新 `npm --prefix viewer ci`。

同一份源码在 Windows 和 Linux 之间共用时（例如放在同步盘里），Linux 上每条 `uv run`/`uv sync` 都加 `UV_PROJECT_ENVIRONMENT=.venv-linux`，否则 uv 会把 Windows 的 `server/.venv` 删掉重建。

`scripts/init_strang.py` 和 `examples/strang-first-step.md` 是作者为一本特定扫描件准备的示例，其他材料请用 `/study:course-init`。模块接口见 [docs/CONTRACTS.md](docs/CONTRACTS.md)，早期的验收记录见 [docs/VALIDATION.md](docs/VALIDATION.md)。

## 范围

当前实现 PDF 导入及按需视觉转写。OCR 文字层用于检索，数学公式必须对照图像；不会在导入时自动转写整本书。Markdown/课件长文本自动导入、视频时间戳引用和独立桌面应用尚未实现。

## 教材与隐私

PDF 与渲染缓存只保存在本地学习库，默认被学习库的 `.gitignore` 排除。请求转写时，页面会作为输入发送给你的 Claude Code 使用的模型服务。请使用你有权使用的材料，不要把教材 PDF、答案键或个人学习库提交到公开仓库。

## 许可证

[MIT](LICENSE)。
