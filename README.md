# back_to_basics · 学习工具（study harness）

用 AI 导师系统地自学理科课本：把 PDF 导入独立的 Obsidian 学习库，组织课程大纲、按步骤写讲义，通过原页引用、预测、自测和轻量交互辅助理解，再把学习成果沉淀为 **概念与定理 / 方法与习题 / 衍生与拓展**。

**AI 管后勤，人做认知工作。** 推导、做题和个人复述由学习者完成。工具保护笔记中的「我的理解」「我的解答」，AI 只能在审阅区反馈。课程完成标记表示推进到了哪里，不等于已经掌握。

## 组成

| 部分 | 位置 | 作用 |
|---|---|---|
| Claude Code 插件 | `.claude-plugin/`、`skills/`、`agents/`、`hooks/` | 10 个 skills（含支线、随手记）、转写子 agent、多课程书签、提交提示与待归位碎片提示 |
| MCP 服务器 | `server/` | 44 个工具；共享材料库、多课程与支线、材料地图与掌握证据、页码、转写稿、进度、判题、笔记、FSRS、碎片与节点图；同进程托管查看器 |
| 讲义查看器 | `viewer/` | 课程首页；Markdown、KaTeX；原书并排连续滚动；预测、自测、线性组合、消元步进器；重开讲义恢复以前的作答；SSE 实时更新 |
| 默认提示词 | `prompts/` | 主提示词和授课模式（互动、讲座）；个人修改存在学习库里，在书桌「设置」里改 |
| 学习库模板 | `templates/vault/` | 导师守则、目录结构、主页 |
| Schema | `schemas/` | Python 与查看器共享的状态和组件格式 |

模型工作由宿主 Claude Code / Codex 会话完成。MCP 服务器不调用模型、不接收订阅凭证。宿主的登录方式、订阅可用性与用量限制以对应服务为准。

## 从源码安装

已验证环境：Windows 11、Claude Code 2.1.303、Node 24、uv、Python 3.13。需要支持 exec-form hook `args` 的 Claude Code。以下命令从 `harness` 目录执行；源码目录需要保留，因为 Python 使用 editable 安装。

```bash
uv tool install --python 3.13 -e server
```

```bash
npm --prefix viewer ci
```

```bash
npm --prefix viewer run build
```

`study-mcp` 和 `study-hook` 需要能在 PATH 上找到。若安装工具提示 PATH 未配置，执行 uv 提示的路径更新步骤，再重开桌面应用或终端。

在你准备作为学习库的文件夹里执行（将绝对路径替换成自己的源码目录）：

```bash
claude plugin marketplace add "C:/path/to/back_to_basics/harness" --scope local
```

```bash
claude plugin install study@back-to-basics --scope local
```

这会只在该文件夹启用插件，不放宽工具权限。本地 marketplace 的插件从源码目录加载；修改 skill 或 hook 后应新开会话。查看器源码修改后需重新 build；Python 依赖变更后需重新执行 uv 安装。

验证安装：

```bash
claude plugin details study@back-to-basics
```

```bash
claude mcp list
```

## 开始学习

1. 在学习库文件夹中新开 Claude Code 会话，使用 `/study:course-init` 导入教材。
2. 用 Obsidian「打开文件夹作为仓库」打开同一目录。
3. `/study:outline` 生成并调整大纲，`/study:teach` 开始或继续上课。
4. 打开工具返回的讲义地址。学习者在查看器作答后，回到对话发一条消息，老师才会收到提交提示并反馈；网页提交本身不会启动模型回合。重新打开讲义时，以前的答案、判定和老师的审阅会恢复在原题下。
5. `/study:practice` 做题，`/study:notes` 整理笔记，`/study:review` 复习，`/study:wrap` 收尾。

讲义按学习进度逐步追加。点讲义里的页码引用，原书在右侧并排打开并定位到该页，可以竖直连续翻阅、跳页、缩放、拖动分隔条调整宽度；窄屏时改为抽屉。查看器的「跟随」控制是否跟着老师的书签跳转；关闭后可以自由阅读。服务器断线后会自动重连并刷新课文。宿主托管的查看器随宿主进程结束；课后不开会话时用下文的 `open_viewer.py` 独立启动。

## 多门课程与支线

一个学习库可以同时有多门课程。课本材料放在全库共享的材料库里（`.study/library/`），多门课可以引用同一本书；讲义、大纲、进度和作答按课程分开；笔记库和复习卡片全库统一，同一概念只有一篇笔记。

- **每个对话绑定一门课。** 会话开始的提示列出各门课停在哪里；`course_open(course=…)` 只切换当前对话，两个对话可以同时上两门课。
- **查看器一个学习库一个服务。** 首页 `http://127.0.0.1:<端口>/` 列出所有课程，课程页在 `/c/<课程 id>/`。端口在 `.study/vault.yaml` 的 `viewer.port`；若需在局域网或 Tailscale 下用 iPad Safari 打开讲义并保留 SSE 实时刷新，可在 `vault.yaml` 设置 `viewer.host: 0.0.0.0`（或在启动脚本传 `--lan` / `--host`），终端和 `course_get` / `lesson_save` 会返回局域网访问地址。
- **支线**（`/study:track`）：一门可以没有课本的课程（`kind: track`），从一条碎片或某个课程单元出发，有目标和边学边加的站（先排 3–5 站）。每站和课程单元一样有讲义、作答和书签，可以引用库里任何材料；以后挂上课本就能升格成正式课程。
- **碎片**也收「以后再问」的问题：上课时冒出、暂不展开的问题用 `capture(text, course, unit)` 存成碎片，碎片记下它从哪里来。旧的自由探索课程和问题箱由 `vault_upgrade` 迁移：空的自由探索课程移除，有专题的改成支线，问题箱里未关闭的问题变成碎片。
- **乱序或重叠的材料**（`/study:outline`）：先建材料地图（每节讲哪些概念），再用 `concept_status` 查已有的掌握证据，按概念依赖编排；单元可以跨材料取页，并标注新学 / 衔接 / 诊断 / 跳过。`outline_coverage` 检查有没有漏排的节。
- **多卷合订、页码重排的书** 用带前缀的页码（引用写成 `cite:<材料>/2-45`）；没有文字层的扫描件从页面图像读目录和页码。

## 随手记与节点

课程是一条线，节点是一张网。概念笔记和随手存下的**碎片**都是节点，通过双链、前置关系和碎片的连线互相连接。格式与接口见 [docs/NODES.md](docs/NODES.md)。

- **存**：书桌首页的「随手贴」输入框（Ctrl+Enter 也能存），或在对话里说「记一下：……」。碎片写进学习库配置的碎片目录（新库为 `灵感碎片/`），原文逐字保存。
- **归位**：由对话里的 AI 完成（书桌服务不调用模型）。它给碎片起标题、归到一个领域（《学科目录》14 个门类，可细到一级学科，如 `理学/数学`）、连上 0–3 个已有节点并各写一句理由，再写一份理解草稿和一个问题。书桌里存下的碎片，会在下次对话时由会话提示交给 AI。
- **看**：书桌节点页 `/#/node/<id>` 显示内容和「连到」「被谁连到」，点哪个就跳到哪个。笔记里的双链在书桌中可点。
- **发芽**：在 Obsidian 里把「理解（草稿）」改成自己的话，状态就变成「发芽」，之后 AI 重新归位也不会覆盖它。

新增的 MCP 工具只有 `capture`、`place`、`nodes` 三个，流程见 `skills/capture/SKILL.md`。现有课程、讲义、作答和笔记格式不受影响。

旧版学习库（材料存放在单个课程下）用 `vault_upgrade` 升级：先自动备份 `.study` 到 `.study-backup/`，再迁移材料，保留原端口。

桌面版预览面板可使用 `.claude/launch.json` 附着到已经运行的课程端口，或启动 `scripts/serve_viewer.py`（加 `--lan` 可同时开放局域网）。单独启动查看器示例（把课程库路径替换掉）：

```bash
uv run --directory server python ../scripts/serve_viewer.py "C:/path/to/vault" --lan
```

课后或不开宿主会话时想重看讲义、做题，用 `scripts/open_viewer.py`（同样支持 `--lan` 或 `--host <IP>`）：同一学习库已有服务就复用，没有就在当前进程启动，并用默认浏览器打开首页；关闭窗口即停止服务。它用服务器虚拟环境里的 Python 运行，启动时不联网解析依赖：

```bash
server/.venv/Scripts/python.exe -I scripts/open_viewer.py "C:/path/to/vault" --lan
```

学习库所在项目根目录的 `打开学习书桌.cmd` 是它的双击包装（内容纯 ASCII，路径相对自身，可发送到桌面快捷方式）。网页作答照常写入 `attempts.jsonl`，下次会话由 hook 提示老师取回。

学习库布局：

```text
学习首页.md  AGENTS.md  CLAUDE.md
灵感碎片/
知识笔记/<门类>/<学科>/
课程路线/<课程>/MOC.md
学习日志/
来源/<材料id>.pdf
.study/                 # 机器状态与答案键；由工具维护
```

计算题使用精确有理数和 SymPy 核验。表达式的有限抽样只能寻找反例，无法证明恒等；无法确定时返回 `pending`，由导师检查定义域、条件和推导。证明题、文字题和消元步骤也需要导师审阅。答案键不由 HTTP 接口下发；预测组件的揭晓文字是讲义的一部分，可以在提交预测后查看。

## 书桌侧边栏里的 Claude

书桌每一页右下角都有「问 Claude」。它打开的是书桌在学习库目录里托管的一个 Claude Code 会话（插件、技能、hook 与终端里相同），
每条消息会附带当前讲义、原书栏的页码和选中的文字；回答里的笔记和页码可以直接点开。

- **自动执行（默认）**：Claude 读写文件、运行命令不再逐次询问（Claude Code 的 bypassPermissions）。侧边栏顶上的开关可以切成
  「逐次询问」，之后需要授权的操作会在侧边栏弹出「允许 / 拒绝」；选择记在本机的 `.claude/desk-chat.json`。两种模式下，
  hook 对 `.study/` 的保护都照常生效。
- **终端接着聊**：点「终端」显示 `claude --resume <id>`，书桌会先松开自己的进程。
- **iPad / 局域网**：书桌对局域网开放（`vault.yaml` 的 `viewer.host: 0.0.0.0`，或启动时加 `--lan`）后，iPad 用启动时打印的
  局域网地址打开书桌。侧边栏能在电脑上运行命令，所以每台设备第一次用都要配对：在电脑的侧边栏点「设备」→「配对新设备」，
  把 6 位码（5 分钟内有效，输错 5 次作废）填进 iPad 的侧边栏。配对过的设备记在本机的 `.claude/desk-devices.json`
  （只存令牌的哈希），随时可以在「设备」里移除。只接受局域网和 Tailscale 地址；带反向代理转发头的请求一律拒绝。

## 在 Linux 上打开学习书桌

同一份源码可以在 Linux 上用（已验证：Fedora、Python 3.13.18、Firefox 160）。`server/.venv` 是 Windows 环境，Linux 改用单独的 `server/.venv-linux`。在 Linux 上直接执行上文的 `uv run` 会把 `server/.venv` 当成自己的环境删掉重建，所以 Linux 上每条 uv 命令都带 `UV_PROJECT_ENVIRONMENT=.venv-linux`。

第一次使用时准备环境（在 `harness` 目录执行，只需一次；Python 依赖变更后重跑第二条）：

```bash
uv python install 3.13
```

```bash
UV_PROJECT_ENVIRONMENT=.venv-linux uv sync --locked --python 3.13 --directory server
```

之后每次打开书桌，在任意终端运行项目根目录的 `打开学习书桌.sh`。它是 `打开学习书桌.cmd` 的 Linux 版：启动或复用同一学习库的服务，用默认浏览器打开首页；按 Ctrl+C 或关闭终端即停止服务。参数原样传给 `open_viewer.py`，例如 `--no-browser`、`--lan`、`--host <IP>`：

```bash
"/path/to/back_to_basics/打开学习书桌.sh"
```

打开后：首页选课程 →「课程目录」→ 点单元；讲义里的页码引用（如「§2.5 p.88–103」）在右侧并排打开原书并定位到该页。端口和监听地址照常读取 `vault.yaml` 的 `viewer`，`host: 0.0.0.0` 时书桌也对局域网开放。

不用包装脚本时的等价命令，以及 Linux 上的后端测试和独立服务：

```bash
server/.venv-linux/bin/python -I scripts/open_viewer.py "/path/to/vault"
```

```bash
UV_PROJECT_ENVIRONMENT=.venv-linux uv run --directory server pytest
```

```bash
UV_PROJECT_ENVIRONMENT=.venv-linux uv run --directory server python ../scripts/serve_viewer.py "/path/to/vault"
```

打开书桌用的是已构建好的 `viewer/dist`，不需要 Node。`viewer/node_modules` 只带安装时所在系统的 esbuild 和 rollup 原生模块，换了系统后 `npm test`、`npm run build` 会报找不到原生模块；先执行 `npm --prefix viewer ci` 换成本系统的依赖。`npm run test:browser` 固定使用 Microsoft Edge，Linux 上暂不可用。

### 在 Linux 上接入 Claude Code

对话里的「记一下」、会话开始的课程状态和待归位提示需要 Claude Code 插件。命令行工具装到 `~/.local/bin`（在 `harness` 目录执行；editable 安装，改 Python 代码后不必重装，依赖变化时重跑）：

```bash
uv tool install --python 3.13 -e server
```

然后在学习库目录注册本地 marketplace 并安装插件：

```bash
claude plugin marketplace add "/path/to/back_to_basics/harness" --scope local
```

```bash
claude plugin install study@back-to-basics --scope local
```

`--scope local` 写入学习库的 `.claude/settings.local.json`，这个文件不随学习库同步，各台机器各写各的。从 Windows 同步或复制过来的学习库若带着指向 Windows 路径的旧设置，执行这两条会改成本机路径。验证：在学习库目录运行 `claude mcp list`，应显示 `plugin:study:study … Connected`。第一次在学习库里开 Claude Code 时会询问是否信任该文件夹，信任后插件的 hooks 才会运行。

## Strang 示例

`examples/strang-first-step.md` 是 §1.1 的原创热身，使用中译本记号，只包含第一步。为本项目的 634 页第五版中译扫描件初始化一个全新的学习库：

```bash
uv run --directory server python ../scripts/init_strang.py "C:/path/to/线性代数导论-Gilbert Strang.pdf" "C:/path/to/new-vault"
```

脚本通过 MCP 导入 PDF、验证已知的页码映射、准备前两章 10 个细化单元和后十章的章节规划。已有非空目录会被拒绝；不会写入模拟作答、理解评分或复习记录。该示例只适用于此版本扫描件，其他材料应使用 `course-init`。

## Codex

核心协议和教学文件不依赖 Claude。Codex 的配置入口：

```bash
codex mcp add study -- study-mcp
```

把每个 `skills/<名称>` 目录链接或复制到学习库 `.agents/skills/<名称>`；保留库根目录的 `AGENTS.md`。Windows 可用目录联接。

Codex 的 hook 输入输出与 Claude Code 相同，`study-hook` 两边通用：`session-start`、`prompt-submit`、`session-end` 原样接入；`guard` 同时识别 Codex 的 `apply_patch` 补丁（含经 Bash 调用的补丁）。Codex 要求先在 `/hooks` 里信任项目或用户 hooks；无法交互信任的环境（如 Memoh）用 `requirements.toml` 托管。没有转写子 agent，宿主顺序读取页面图片。

已在 Memoh 云端工作区（Debian 13、Codex 0.164）实测：43 个工具、9 个 skills、会话开始提示、`apply_patch` 拦截、回合结束同步和查看器都可用。Memoh 自带的 agent 也可以当导师：`study-hook memoh` 接 Memoh 自己的 hook 协议，每轮注入守则和学习状态、拦截 `.study/` 写入、回合结束同步。部署方式、两种导师的差异与 git 笔记同步（`study-sync`）见 [deploy/memoh/README.md](deploy/memoh/README.md)。

## 范围与验证

当前实现 PDF 导入及按需视觉转写。OCR 文字层用于检索，数学公式必须对照图像；不会在导入时自动转写整本书。Markdown/课件长文本自动导入、视频时间戳引用、Manim 和独立桌面 GUI 尚未实现。不同视觉模型的系统转写质量与用量比较也尚未完成。

验证命令：

```bash
uv run --directory server pytest
```

```bash
npm --prefix viewer test
```

```bash
uv run --directory server python ../scripts/e2e_smoke.py "C:/path/to/线性代数导论-Gilbert Strang.pdf" "C:/path/to/empty-test-vault"
```

最后一个命令会写入**模拟学习数据**，必须使用单独的测试目录。

浏览器冒烟测试用本机 Microsoft Edge（无头），对学习库**副本**运行（脚本只接受系统临时目录下的库）：先把库复制到临时目录、在副本的 `vault.yaml` 改用另一个端口并启动 `serve_viewer.py`，再运行：

```bash
npm --prefix viewer run test:browser -- --vault "<临时副本>" --url http://127.0.0.1:4790
```模块接口见 [CONTRACTS.md](docs/CONTRACTS.md)，本次验收记录见 [VALIDATION.md](docs/VALIDATION.md)。

## 教材与隐私

PDF 与渲染缓存保存在本地学习库，默认被学习库 `.gitignore` 排除。请求宿主视觉模型转写时，页面会作为输入发送给宿主使用的模型服务。请使用你有权使用的材料，不把教材 PDF、答案键或个人学习库提交到公开工具仓库。

### 知识图谱和学科笔记

从书桌首页进入「知识图谱」即可查看整库。前置知识排在左侧，课程大纲和笔记出处为其余笔记提供顺序。颜色区分课程和学科，跨线节点混合相邻的颜色。点击节点、搜索、筛选只改变高亮。滚轮、双指或加减按钮可缩放，拖动画布可平移，「适配全图」可复位。全屏时仍可选点并打开笔记。下方「拓展方向」列出隔一个节点能连到的笔记，以及经过的中间节点。点「阅读」打开全文，浏览器后退可回到原起点。已同步并打开同名库的设备上可从笔记页跳到 Obsidian。

在学习对话里展开碎片时，导师用 `note_upsert` 的 `fields.source_fragment` 关联原碎片，将结论、证明与推导和用途写进 `知识笔记/<门类>/<学科>/`。`fields.domain` 可指定分支所属学科。历史目录仍可读取，节点地址继续使用原有 id。审阅意见在对话或学习日志中保留。
