# 本地验收记录

验收日期：2026-10-22；最终前端回归与构建：2026-10-23。环境：Windows 11、Claude Code 2.1.303、Node 24、Python 3.13。

## 已执行

| 检查 | 结果 | 实际覆盖 |
|---|---|---|
| Python 后端完整测试 | **195 passed** | PDF/页码、课程、大纲、讲义校验、判题、提交、hooks、笔记保护、FSRS、HTTP |
| 前端 Vitest | **37 passed，6 个文件** | 共享 schema、精确分数、行操作、组件故障恢复、断线恢复、初始链接保留与跟随滚动竞态 |
| TypeScript + Vite build | **通过** | 生产资源已构建；仍有大于 500 kB 的 bundle 提示 |
| 真实 MCP stdio 端到端 | **49/49** | 31 工具名称、634 页教材导入、引用、转写保存、讲义、HTTP 作答、完整提交领取、笔记保护、复习、hooks |
| 插件与 marketplace 严格校验 | **通过** | 分别验证 plugin.json 与 marketplace.json |
| 本地安装后 `claude mcp list` | **Connected** | `plugin:study:study` |
| 实际宿主初始化（不调用模型） | **通过** | 8 个 `study:*` skills、`study:page-transcriber`；SessionStart hook 成功注入真实课程书签 |
| 浏览器中的真实学习库 | **通过** | 首课、2 个自测组件、课程选择、无 KaTeX/控制台错误；p.2 打开 PDF 第22页 |
| 浏览器实时更新 | **通过** | 经保存 API 触发 SSE 后 lesson GET 次数增加；关闭跟随后 scrollY 保持240、hash不变 |
| 窄屏 | **通过** | 375px 视口无页面横向溢出，无公式解析错误 |
| 真实库的数据隔离 | **通过** | 20 个大纲单元，尚无作答日志、待复习卡片和模拟理解评分 |

端到端测试只在临时库运行。真实学习库是项目根目录的 `vault/`，包含前两章 10 个按节单元和后十章按章规划。§1.1 只有第一步原创热身，后续讲义等待实际教学推进。

## 本轮修复

- 表达式在有限样本上相等不再判为恒等。无法证明时返回 `ok: null`，作答为 `pending`；找到反例仍可判错。
- hook 只预览未读提交，不消费记录。老师调用 `attempts_pending` 后才能领取全部完整内容，长证明和消元步骤不会被预览截断吞掉。
- 同行消元/交换、零倍缩放显示行内错误，保留原矩阵和历史，允许继续操作与撤销。
- 后端使用 CommonMark 解析 widget，引用块与列表内的组件同样接受 schema、重复 id、答案键检查，HTTP 能找到它们。
- SSE 重连重新获取课程与当前讲义；过期请求不能覆盖较新进度；异步响应采用当前跟随偏好。
- 首次 SSE 连接保留用户直接打开的章节或目录链接；只有重连时才按当前跟随设置恢复书签。
- 开启跟随立即清除待恢复的旧滚动位置，避免在响应与动画帧之间快速切换后跳回过期位置。这两处最终修复已核对源码，并通过新增的三个回归用例和生产构建。

## 验证边界

- 前端断线重连、乱序响应和跟随开关竞态由带模拟 EventSource/fetch 的组件测试覆盖。桌面预览重启会新建页面，因此未把这次重启当作保留原页面的真实网络重连验收。
- 当前已验证实际宿主执行 SessionStart；UserPromptSubmit、写入保护和 SessionEnd 的处理逻辑由测试及直接 hook 调用覆盖，尚未用完整模型教学回合逐一触发所有宿主事件。
- Obsidian `#page=` 链接生成已验证，未实际操作 Obsidian 点击跳页。
- Codex 尚未在本机安装和验收。MCP 与教学文件可供接入，不宣称完全对等。
- 没有完成两种视觉模型的系统对照、10 页人工校对基准或 token 成本测量。现有转写试验不能支持模型优劣结论。
- 尚未与学习者完成 §1.1–1.3 的真实教学循环，因此不把软件测试通过等同于教学效果验证。
- Markdown/其他长文本材料自动导入、视频引用、Manim、独立 GUI 不在当前实现中。

## 官方接口依据

- [Hooks reference：exec form 支持 command + args](https://code.claude.com/docs/en/hooks)
- [Plugin loading：本地 marketplace 原位加载与会话刷新](https://code.claude.com/docs/en/plugins/loading)

当前 hooks 配置的 exec 形式已由实际 Claude Code 2.1.303 启动事件验证，不需要改成 shell 拼接命令。

---

# v0.2 验收（2026-10-23）：原书并排、作答恢复、多课程、跨材料编排

起因是 §1.1–1.2 试学后的四点反馈：原书与讲义并排并能竖直滚动；重开讲义看到以前的提交；多门课程并行、笔记统一、课程外自由探索；乱序或与已学重叠的材料要能联系编排。

| 检查 | 结果 |
|---|---|
| 后端完整测试 | **271 passed** |
| 前端 Vitest | **61 passed，9 个文件**；生产构建通过（仍有 >500 kB 提示） |
| 真实 Strang PDF + MCP 端到端 | **52/52**，含 43 个工具名、库级材料、课程路由、作答恢复接口 |
| Edge 无头浏览器（`npm run test:browser`，真实鼠标键盘，学习库副本） | 通过：首页与旧链接跳转；u1.2 恢复答案/次数/导师审阅，刷新不产生新提交（POST 为 0）；引用点击后原书并排定位并高亮；懒加载、跳页 `78`/`#100`、拖动宽度并持久化；Esc 仅在焦点在面板内时关闭；375 px 抽屉、背景点击关闭、无横向溢出；SSE 审阅更新且不覆盖正在编辑的文字 |
| 真实学习库迁移 | 完成：材料与 12 页转写稿移入 `.study/library/`，端口仍 4698，建立自由探索；备份 `vault/.study-backup/20261023T174846447864`；迁移后 35 条作答、5 张到期卡片、书签不变；重复执行不写入 |
| 插件校验 | `claude plugin validate --strict` 通过；9 个 skills |

## 主要变化

- 材料库提到学习库级别，多门课可共享同一份材料；每个对话绑定自己的当前课程。
- 查看器一个学习库一个服务：首页 `/`，课程 `/c/<id>/`；原书改为右侧连续滚动面板（窄屏抽屉）。
- 新增 `attempts` 恢复接口与 SSE 事件；组件恢复后不会自动重提。
- 新增材料地图、`concept_status`（笔记熟练度、复习稳定度、作答证据、跨课程出现位置）、`outline_coverage`；大纲单元支持跨材料页段与 learn / bridge / check / skip。
- 自由探索课程、问题箱；笔记出处默认合并，多材料记号对照段。
- 带卷前缀的页码（`2-45`），支持多卷合订、无文字层的扫描件。

## 边界

- 两次独立代码复核都没有完成：一次因额度中断，一次卡住后被停止。最关键的迁移安全、答案键不下发、路径越权、恢复与防重提逻辑已由主会话逐段审阅，并在迁移副本上实测。
- 《微积分学教程》尚未导入；它没有文字层，导入时需要读页面图像来确定目录和页码。
- 材料地图、掌握证据驱动的大纲编排目前只有工具和流程说明，还没有在真实的第二门课上走过一遍。
- Codex、Obsidian 内点击跳页仍未实机验收。

---

# 课后入口（2026-10-27）

新增 `scripts/open_viewer.py` 与学习库根目录的 `打开学习书桌.cmd`：不开宿主会话也能启动或复用查看器并打开浏览器。

| 检查 | 结果 |
|---|---|
| 端口上已有同库服务（真实学习库，4698） | 复用，不重复启动，退出码 0 |
| 端口空闲（临时库，4791） | 进程内启动；`/health` 与 `/` 正常，`/api/courses` 返回空课程；第二次运行复用；结束进程后端口释放 |
| 学习库目录不存在 | 打印原因，退出码 1，`.cmd` 随后 `pause` |
| `.cmd` 经 PowerShell 实际执行：真实库复用 / 目录下没有虚拟环境 | 前者退出码 0；后者给出 `uv sync` 提示并 `pause` |

## 边界

- 没有从资源管理器真实双击；输出经管道捕获并按 GBK 解码核对。控制台窗口里的中文显示（Python 对控制台使用 Unicode 接口）、窗口标题和默认浏览器的实际弹出，都还没亲眼看过。
- 没有通过独立启动的服务提交过一次真实作答；提交走的是与宿主托管完全相同的 `create_app`，由既有 HTTP 测试覆盖，本次未重跑后端测试套件。
- 未改动 `study_harness` 包与查看器前端。

---

# Memoh 内置导师与审查修复（2026-11-05–06）

环境：Windows 11；Memoh Cloud 的 Debian 13 工作区；Memoh 自带 agent 使用 GPT-6.1-Sol。真实学习库为 `/data/study-vault`，文件写保护测试在独立的 `/data/study-test` 进行。

| 检查 | 结果与覆盖 |
|---|---|
| Windows 后端完整回归 | **296 passed，1 skipped**；包含原有 Claude/Codex hooks，以及 Memoh 状态注入、文件写保护、补丁移动目标、同步锁忙后的强制重试 |
| 云端相关回归 | **36 passed in 21.42s**，退出码 0；`tests/test_hooks.py`、`tests/test_vault_sync.py` |
| 云端安装 | v5 包 SHA256 `8c14a967affade5295ff0714ef1d37c4e60f1ef5c077f7e3398465a833c0fb5f` 核对一致，解包和 `setup.sh install` 均退出 0；共 8 条学习 hooks |
| 内置 agent 的工具与 skills | 43 个 study MCP 工具均可见；实际调用课程查询；`list_skills` 返回全部 9 个学习 skills |
| 新学习会话 | 首轮读取库内 `AGENTS.md`、查询真实书签并汇总两门课进度；后续回合系统提示长度由 13,404 增至 20,689 字节，与守则和状态注入一致；临时日志 hook 已移除 |
| 课本图像 | `page_image(inline=true)` 的图像被转成截断文本；内置 `read` 打开返回的 PNG 后能辨认《微积分学教程》封面标题，因此使用路径加 `read` 的流程 |
| 写入与移动保护 | 内置 `write` 直接写测试库 `.study/` 被拒；内置 `apply_patch` 将测试笔记移动到 `.study/` 也被拒。拒绝后源文件与内容保留、目标不存在，随后仅删除本次创建的测试源文件 |
| 服务进程 | 更新后核对 PID 命令行，定向重启同步进程；查看器 `/health` 返回 HTTP 200 和正确的学习库根目录 |
| 真实数据隔离 | 部署和保护测试前后，真实库 `.study/` 的 2,562 个文件内容摘要一致；未推进真实课程或写入模拟作答 |

审查确认的两项问题均已修复：Memoh 的 `BeforeFileWrite` 对移动补丁只报告源路径，现在增加 `PreToolUse` 检查原始补丁的目标；强制同步遇到锁占用时，现在保留 `force`，每秒重试直到完成一次同步尝试。

2026-11-06 收尾只读检查：v5 包摘要仍一致，8 条 hooks 中没有临时检查项；查看器与同步进程均在根 cgroup 持续运行，HTTP 健康检查通过；同步为 `ok`，`ahead=0`、`behind=0`，云端工作树干净。本次移动测试的两个路径和临时提示词长度日志均不存在。

验证边界：

- 这些检查确认宿主适配、工具接入和保护机制可用，没有进行完整的新单元教学或视觉模型质量对照。
- Memoh 自带 agent 的对话共享同一个 study MCP 当前课程，同一时间只在一个对话上课；Codex 与 Memoh 导师也不同时修改同一学习库。
- hook 对可识别的文件写入与补丁做保护，不是任意 shell 命令的文件系统隔离；异常时按现有设计放行。
- 工作区按需唤醒仍不发出 `WorkspaceStart`，服务恢复依赖 MCP 启动或 Codex 会话入口。同步拉取期间的文件锁限制仍存在，详见部署说明。

---

# Linux 上打开学习书桌（2026-11-24）

环境：Fedora（内核 7.3，Wayland 桌面）、uv 0.13.7、uv 托管的 Python 3.13.18、Firefox 160、Node 24。新增项目根目录的 `打开学习书桌.sh` 和 README「在 Linux 上打开学习书桌」一节；Linux 环境放在 `server/.venv-linux`（已加入 `.gitignore`），Windows 的 `server/.venv` 未改动。

| 检查 | 结果 |
|---|---|
| 准备环境 | `uv python install 3.13` 后，`UV_PROJECT_ENVIRONMENT=.venv-linux uv sync --locked --python 3.13` 一次装好；再次执行 `--dry-run` 显示无改动 |
| Linux 后端完整测试 | **296 passed，1 skipped**（`UV_PROJECT_ENVIRONMENT=.venv-linux uv run --locked pytest`），与 Windows 结果一致 |
| 干净终端启动（`env -i`，只有 HOME/PATH/LANG，从 `/` 执行） | 学习库副本（端口改 4791、监听 127.0.0.1）上启动；`/health` 指向副本，`/api/courses` 列出三门课 |
| 第二次运行 | 复用已有服务，退出码 0 |
| Ctrl+C（前台进程收到 SIGINT） | 退出码 0，端口释放 |
| 缺少 `.venv-linux` | 打印两条准备命令，退出码 1 |
| Firefox 无头浏览器（playwright-core 的 `moz-firefox` 通道，真实点击） | 首页 →「课程目录」→「逆矩阵」打开 u2.5，KaTeX 288 处；点「§2.5 p.88–103」右侧并排打开原书，高亮并定位 PDF 第 108 页，截图页脚为印刷页 88；正文「§2.5 p.89」定位 PDF 第 109 页；390 px 窄屏以抽屉打开、无横向溢出、Esc 关闭；原书页图请求 11 次全部 200；无控制台错误 |
| 数据隔离 | 只在副本上运行；浏览过程没有 POST，副本 `attempts.jsonl` 摘要前后一致；真实 `vault/` 未启动服务、未写入 |

验证边界：

- 没有在桌面上弹出默认浏览器（测试都带 `--no-browser`），`xdg-open` 打开 Firefox 这一步没有亲眼看过。
- `--lan` 与真实学习库的 `host: 0.0.0.0` 在 Linux 上没有测，也没有从 iPad 访问。
- 启动输出还没打印完就按 Ctrl+C 时，会显示一段 `KeyboardInterrupt` 调用栈；服务照样停止，只是不美观。
- 前端 `npm test` / `npm run build` 在 Linux 上因 `node_modules` 只有 Windows 原生模块而失败，未执行 `npm ci` 替换；`npm run test:browser` 固定用 Edge，Linux 上未运行，本次的 Firefox 脚本没有加入仓库。
- 未改动 `study_harness` 包与查看器前端。

---

# 随手记与节点 v1（2026-11-25）

契约见 [NODES.md](NODES.md)。环境：Fedora、Python 3.13.18、Node 24、Firefox 160、Claude Code 2.1.327（会话初始化报告的模型为 `codex/gpt-6.2-sol`，即本机 Claude Code 当时的模型配置）。

| 检查 | 结果 |
|---|---|
| 后端完整测试 | **326 passed，1 skipped**（新增 `test_nodes.py` 30 项：存取、归位校验、改名、发芽不覆盖、原文逐字、图与反向边、`md` 转换、三个 HTTP 接口、hook 提示与不加载 `mcp`） |
| 前端 | Vitest **79 passed，12 个文件**（新增 `nodes.test.tsx` 9 项）；`tsc -b` 与 `vite build` 通过 |
| 书桌存碎片（Firefox，真实 Ctrl+V 粘贴 + Ctrl+Enter） | 存下后输入框清空，「最近碎片」出现并标「待归位」；节点页原文逐字显示 |
| 真实会话 1：只说「今天状态一般，先不上新课」 | 会话开始提示含「待归位碎片：1」；AI 加载 `study:capture`，调用 `nodes`、`place` 归位（理学/数学，连到逆矩阵、矩阵乘法，各附理由），然后只用两句话告知，未开新课 |
| 真实会话 2：「记一下：……A=LU……」 | `capture` → 5 次 `nodes` 查询 → `place`（连到消元矩阵、逆矩阵和上一条碎片）；同一回合按 prompt-submit 提示把书桌里另一条待归位碎片归到「教育学」。hook 日志确认 session-start 与 prompt-submit 输出 |
| 连线往返（Firefox） | 碎片页 → 点「逆矩阵」/「消元矩阵」→ 笔记页（KaTeX 正常）「被谁连到」里有该碎片及理由 → 点回碎片页；浏览器后退两次依次回到笔记页、碎片页 |
| 发芽 | 节点页开着时改文件里的草稿，切回窗口自动刷新为「发芽」并显示新文字；随后再 `place` 返回 `sprout` 和警告，学习者文字保留，问题与连线照常更新 |
| 窄屏 | 390 px 节点页单栏排列，无横向溢出；全程无页面错误或控制台错误 |
| 数据隔离 | 只在学习库副本上运行（端口 4791，监听 127.0.0.1，副本的 git remote 已删除，同步无法推送）；真实 `vault/` 未启动服务、未写入，没有 `05-碎片/` |

本轮修复：连线理由里的公式（如 `$E^{-1}$`）原先显示为源码，改为按 KaTeX 渲染并加测试。

验证边界：

- 真实学习库在这台 Linux 上还没接好 Claude Code：`study-mcp`、`study-hook` 不在 PATH，库里 `.claude/settings.local.json` 指向 Windows 路径。本次用 `--plugin-dir` 和临时 PATH 运行。
- Obsidian 没有实际打开，改草稿用直接写文件模拟保存。中文输入法逐字输入未测，测的是粘贴。
- Playwright 在 Firefox 下的 `fill()` 不会触发 React 的输入事件（测试工具的限制，真实键盘和粘贴正常），验收脚本改用真实 Ctrl+C / Ctrl+V。
- Codex 与 Memoh 下的待归位提示（Memoh 走 `UserMessageReceived`）未实测；iPad 未测。
- 归位质量只看了 3 条样本；书桌存下时的 `hints` 只做字面匹配。

## 补充：真实学习库接入 Claude Code（2026-11-25）

按 README「在 Linux 上接入 Claude Code」执行：`uv tool install --python 3.13 -e server` 装好 `study-mcp`、`study-hook`、`study-sync`；在真实学习库目录 `claude plugin marketplace add … --scope local` 与 `claude plugin install study@back-to-basics --scope local`，`.claude/settings.local.json` 的 marketplace 路径由 Windows 改为本机（原文件已另存备份）。

| 检查 | 结果 |
|---|---|
| `claude plugin details`（真实学习库） | 10 个 skills（含 capture）、1 个 agent、4 个 hooks、1 个 MCP 服务器 |
| `claude mcp list`（真实学习库） | `plugin:study:study … Connected` |
| hooks 直接调用（真实学习库，只读） | session-start 返回三门课状态与「待归位碎片：0」；prompt-submit 无待办时不输出；guard 拒绝直接写 `.study/` |
| 「记一下」整轮（学习库副本，用已安装的配置，不加 `--plugin-dir`、不改 PATH） | 会话开始提示 → `study:capture` → `capture` → `nodes` ×3 → `place`（理学/数学；库里没有相关微积分节点，未硬连）；46 个 study 工具可见 |
| 真实数据 | 接入前后只有 `.claude/settings.local.json` 变化；`sessions.jsonl` 摘要不变，没有 `05-碎片/`，git 状态与接入前相同 |

说明：插件安装会在 `~/.claude/plugins/cache/` 留一份 harness 快照（约 450 MB，含虚拟环境与 `node_modules`），会话启动时报告的插件路径是源码目录。在副本里运行时 Claude Code 自动为副本路径加了一条 local 安装记录，已用 `claude plugin uninstall --scope local --keep-data` 移除。真实学习库里的交互式会话（含首次信任提示）未在本次运行，留给学习者第一次使用时确认。
