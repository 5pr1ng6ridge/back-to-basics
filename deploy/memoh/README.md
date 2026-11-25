# 在 Memoh 云端工作区运行（Codex 或 Memoh 自带 agent）

导师由 Memoh 工作区里的 Codex 或 Memoh 自带的 agent 担任；笔记用私有 git 仓库同步到学习者的 Obsidian（各设备装 Obsidian Git）。两种导师用同一个学习库、同一套服务，新建会话时在「Agent」里选择。

## 组成

| 文件 | 作用 |
|---|---|
| `setup.sh` | 一次性安装：`install`（工具、Memoh hooks 与 skills、Codex hooks）、`key`（仓库部署密钥）、`vault`（克隆学习库并启动服务） |
| `memoh-up.sh` | 幂等地拉起服务：写入 Codex 托管 hooks、确保 ssh、为每个登记的学习库启动查看器和 `study-sync loop` |
| `study-mcp` | Memoh「MCP」页登记的命令：先在后台运行 `memoh-up.sh`，再启动 MCP 服务器 |
| `requirements.toml` | Codex 托管 hooks，安装到 `/etc/codex/requirements.toml` |
| `codex-hooks/` | Codex hooks 入口：会话开始提示、作答预览、`.study/` 编辑拦截、回合结束同步、会话结束记录 |
| `memoh-hook` | Memoh 自带 agent 的 7 条学习 hooks 入口；另有一条 WorkspaceStart hook 启动服务 |
| `probe.sh` | 部署前的只读环境探测 |

## 为什么这样接

- **Codex 配置由 Memoh 管理。** 每个 Agent 的 `$CODEX_HOME/config.toml` 在 Agent 启动时被覆盖，`codex mcp add` 和 hook 信任记录（`hooks.state.*.trusted_hash`）都留不住。所以 MCP 在 Bot 设置的「MCP」页登记，hooks 用 `requirements.toml` 托管（策略信任，无需逐个审核）。
- **工作区空闲会停止。** 停止后后台进程全部退出。三个入口都会调用 `memoh-up.sh`：Memoh 的 `WorkspaceStart` hook、MCP 启动、Codex `SessionStart`。任一触发即可恢复，重复调用无副作用。
- **每条命令有自己的 cgroup。** Memoh 为每次执行建一个 `/kibotos-guest/session-*` cgroup，执行结束时连同子进程一起清掉；`setsid nohup` 挡不住。`memoh-up.sh` 启动后台进程后用 `sudo` 把它移到根 cgroup，这样由 `WorkspaceStart` hook 拉起的服务才能留下来。
- **`/data` 持久，实测 `/` 也跨重启保留。** 工具、密钥、学习库都在 `/data`；`/etc/codex/requirements.toml` 和 apt 装的 ssh 仍由 `memoh-up.sh` 每次检查补齐（镜像不带 apt 索引，先 `apt-get update`）。
- 「停止」工作区后它会马上被重新拉起；Codex app-server 随工作区启动，不需要先开会话。

## Memoh 自带 agent 当导师

Memoh 自带 agent 的约定和 Codex 不同，`setup.sh install` 已做了相应适配（2026-11 在 Memoh Cloud 上用 GPT-6.1-Sol 实测）：

| 差异 | 处理 |
|---|---|
| 只自动读 `/data/AGENTS.md`，不读会话文件夹里的守则 | 学习会话每轮由 `BeforePromptBuild` hook 把学习库的 `AGENTS.md`、本环境说明和当前学习状态加进系统提示 |
| 每轮的 hook 不知道会话在哪个文件夹 | 会话第一次调用 `study_*` 工具后（`PostToolUse`；MCP 调用不触发 `PreToolUse`），记下“会话 → 学习库”（`/data/.local/state/study-memoh/sessions.json`）。在此之前每轮只加两行指引：工作目录是学习库时先读守则、查进度 |
| 只认真目录里的 skills，跳过符号链接 | skills 复制到 `/data/skills/user/personal/`（Bot 的所有会话都能看到这 9 个 skills）；更新 harness 后重新运行 `setup.sh install` |
| MCP 返回的图片不会交给模型 | 环境说明要求 `page_image` 不用 inline，拿到路径后用 `read` 打开（`read` 能看 PNG） |
| 写文件走自己的 `write`/`edit`/`apply_patch` | `BeforeFileWrite` 拒绝写入 `.study/`；`PreToolUse` 检查原始补丁的移动目标（Memoh 的文件事件只报告源路径）；`BeforeWorkspaceCommand` 拦截经命令打的补丁 |
| 回合结束 | `TurnEnd` hook 只放一个请求文件，正在运行的 `study-sync loop` 一秒内开始同步；遇到锁占用保留请求，每秒重试，回复不用等 git |
| 阅读器作答、同步提示 | `UserMessageReceived` hook 随学习者的消息附上 |

注意：

- Bot 的所有会话共用一个 study MCP 进程，`course_open` 对所有会话同时生效；同一时间只在一个会话里上课（Codex 会话各有自己的进程，不受影响）。
- Memoh 的长期记忆会从对话里自动抽取事实。实测上课对话没有产生记忆；介意的话在 Bot 设置「通用 → 记忆」关闭。
- 每轮注入的守则约 7 KB，可缓存；`/data/AGENTS.md` 是 Bot 自己的说明，不需要修改。
- hooks 失败一律放行（`on_error: ignore`），不会卡住 agent。

## 同步规则（`study-sync`）

- 每 60 秒一轮，Codex 或 Memoh 自带 agent 每个回合结束后再立即跑一轮：提交服务器上的改动 → 拉取学习者的提交（变基）→ 推送。笔记最后一次修改后 20 秒内不提交，避免提交到一半的文件；回合结束触发的那一轮不等待。
- 提交前检查「我的理解」「我的解答」：服务器上这两段的任何未提交改动都来自 agent 直接改文件，会从 HEAD（学习者版本）恢复；被删的、含学习者原文的笔记会整篇恢复；新笔记里由 agent 填写的这两段会重置为占位符。下一次 hook 会告诉导师。
- 提交前会先取消暂存，所以 agent 用 `git mv` 改名的笔记按「删除 + 新建」处理，学习者原文随文件一起移动，不会被当成代写。
- 两边改了同一处时以学习者为准：服务器未推送的提交另存到 GitHub 分支 `conflict/<时间>-<提交>`，服务器切回学习者的版本，同步继续；下一次 hook 告诉导师分支名。另存失败（离线、期间又有改动）就保留本地提交，下一轮重试。
- 离线超过 30 分钟、推送被拒或出错时，hook 也会提示导师，同一问题只提示一次（会话开始时仍会重复）。
- 已知限制：拉取（合并、变基）期间不持有笔记文件锁，与 MCP 同时写同一文件的那几秒内可能丢掉一方的改动；受保护段落仍有下一轮的恢复兜底。
- 状态在 `<学习库>/.git/study-sync.json`，不随仓库同步。`study-sync status --root <学习库>` 查看。

## 部署步骤

1. 在 Memoh 文件面板上传 `harness.tar.gz`（不含 `.venv`、`node_modules`、`.git`）和学习库仓库外的文件包（`来源/*.pdf`），在 Codex 会话里解包到 `/data/back_to_basics/`。
2. `bash /data/back_to_basics/harness/deploy/memoh/setup.sh install`
3. `bash …/setup.sh key`，把打印的公钥加为仓库 Deploy key（允许写入），例如 `gh repo deploy-key add key.pub --repo <owner>/<repo> --allow-write`。
4. `bash …/setup.sh vault /data/<学习库> git@github.com:<owner>/<repo>.git /data/<文件包>.tar.gz`
5. Bot 设置 → MCP：命令 `/data/back_to_basics/harness/deploy/memoh/study-mcp`，工作目录和环境变量 `STUDY_ROOT` 设为学习库，再加 `PYTHONUTF8=1`。
6. 侧边栏「新建文件夹」选择该学习库目录，在其中新建会话上课，「Agent」选 Codex 或 Memoh。

学习库的 `.gitignore` 需排除 `.codex/`、`.agents/`（服务器专用的绝对路径链接）和含令牌的插件数据，见模板与 `vault/.gitignore`。

测试结果、真实 Memoh 会话验收及验证边界见 [验收记录](../../docs/VALIDATION.md#memoh-内置导师与审查修复2026-11-0506)。
