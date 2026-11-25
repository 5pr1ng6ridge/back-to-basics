#!/usr/bin/env bash
# One-time setup of the study harness in a Memoh workspace (run inside the workspace).
#
#   setup.sh install                       install/refresh tools, Memoh hooks and skills, Codex hooks
#   setup.sh key                           create the vault deploy key and print its public half
#   setup.sh vault <dir> <git-url> [tgz…]  clone the vault, unpack untracked files (PDFs, text layers), link skills, start services
#
# Every step is idempotent. Secrets never leave the workspace: only the public key is printed.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
HARNESS=$(cd "$HERE/../.." && pwd)
KEY=/data/.ssh/study_vault
VAULTS=/data/.config/study-memoh/vaults
SKILLS=/data/skills/user/personal
GITHUB_ED25519=SHA256:+DiY3wvvV6TuJJhbpZisF/zLDA0zPMSvHdkr4UvCOqU
say() { printf '== %s\n' "$*"; }

install_tools() {
  say "安装 study-mcp / study-hook / study-sync"
  uv tool install --quiet --reinstall --python 3.13 -e "$HARNESS/server"
  chmod +x "$HERE"/*.sh "$HERE/study-mcp" "$HERE/memoh-hook" "$HERE"/codex-hooks/*
  say "登记 Memoh hooks（/data/.memoh/hooks.json）：启动服务，以及 Memoh 自带 agent 的学习会话"
  python3 - "$HERE" <<'PY'
import json, sys
from pathlib import Path
path, here = Path("/data/.memoh/hooks.json"), sys.argv[1]
data = json.loads(path.read_text()) if path.exists() else {"version": 1, "enabled": True, "hooks": []}
hook = f"sh {here}/memoh-hook"
ours = [
    ("学习工具：启动查看器与笔记同步", "WorkspaceStart", None, f"env STUDY_UP_TRIGGER=workspace-start bash {here}/memoh-up.sh", "60s"),
    ("学习工具：守则与学习状态", "BeforePromptBuild", None, hook, "10s"),
    ("学习工具：作答与同步提示", "UserMessageReceived", None, hook, "10s"),
    ("学习工具：识别学习会话", "PostToolUse", "^study_", hook, "10s"),  # MCP calls skip PreToolUse
    ("学习工具：检查补丁移动目标", "PreToolUse", "^apply_patch$", hook, "10s"),
    ("学习工具：禁止直接改 .study", "BeforeFileWrite", r"(^|/)\.study(/|$)|^apply_patch$", hook, "10s"),
    ("学习工具：禁止经命令打补丁改 .study", "BeforeWorkspaceCommand", r"\*\*\* Begin Patch", hook, "10s"),
    ("学习工具：回合结束同步笔记", "TurnEnd", None, hook, "10s"),
]
names = {name for name, *_ in ours}
data["hooks"] = [h for h in data.get("hooks", []) if h.get("name") not in names]
for name, event, matcher, command, timeout in ours:
    # on_error=ignore: a broken study hook must never block the agent's tools or turns
    entry = {"name": name, "event": event,
             "actions": [{"type": "command", "command": command, "timeout": timeout, "on_error": "ignore"}]}
    if matcher:
        entry["matcher"] = matcher
    data["hooks"].append(entry)
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
PY
  # Memoh's own agent skips symlinked skill folders, so it gets real copies.
  say "复制 skills 到 $SKILLS（Memoh 自带 agent 用）"
  for skill in "$HARNESS"/skills/*/; do
    mkdir -p "$SKILLS/$(basename "$skill")"
    cp -a "$skill". "$SKILLS/$(basename "$skill")/"
  done
  bash "$HERE/memoh-up.sh"
  say "Codex 托管 hooks：$(cmp -s "$HERE/requirements.toml" /etc/codex/requirements.toml && echo 已安装 || echo 未安装)"
}

make_key() {
  for _ in $(seq 30); do  # memoh-up installs openssh-client; another run may hold its lock
    command -v ssh-keygen >/dev/null && break
    bash "$HERE/memoh-up.sh"; sleep 2
  done
  command -v ssh-keygen >/dev/null || { echo "openssh-client 安装失败，见 /data/.local/state/study-memoh/up.log" >&2; exit 1; }
  mkdir -p /data/.ssh && chmod 700 /data/.ssh
  [ -f "$KEY" ] || ssh-keygen -q -t ed25519 -N '' -C "memoh-study-vault" -f "$KEY"
  if ! ssh-keygen -F github.com -f /data/.ssh/known_hosts >/dev/null 2>&1; then
    scanned=$(ssh-keyscan -t ed25519 github.com 2>/dev/null)
    [ "$(printf '%s\n' "$scanned" | ssh-keygen -lf - | awk '{print $2}')" = "$GITHUB_ED25519" ] \
      || { echo "github.com 主机密钥指纹不符，已停止" >&2; exit 1; }
    printf '%s\n' "$scanned" >>/data/.ssh/known_hosts
  fi
  say "部署公钥（只需添加到 GitHub 仓库 Deploy keys，勾选写权限）："
  cat "$KEY.pub"
}

setup_vault() {
  local dir=$1 url=$2 tgz
  shift 2
  local ssh_cmd="ssh -i $KEY -o IdentitiesOnly=yes -o BatchMode=yes -o UserKnownHostsFile=/data/.ssh/known_hosts"
  if [ ! -d "$dir/.git" ]; then
    if [ -d "$dir" ] && [ -n "$(ls -A "$dir")" ]; then echo "$dir 非空且不是 git 仓库，已停止" >&2; exit 1; fi
    say "克隆 $url → $dir"
    GIT_SSH_COMMAND="$ssh_cmd" git clone --quiet "$url" "$dir"
  fi
  git -C "$dir" config core.sshCommand "$ssh_cmd"
  git -C "$dir" config core.quotepath false
  git -C "$dir" config user.name "学习导师（Memoh）"
  git -C "$dir" config user.email "tutor@study-vault.invalid"
  for tgz in "$@"; do
    say "解包 $tgz（只补齐仓库外的文件，已有文件不覆盖）"
    tar -xzf "$tgz" -C "$dir" --skip-old-files
  done
  mkdir -p "$dir/.agents/skills"
  for skill in "$HARNESS"/skills/*/; do ln -sfn "${skill%/}" "$dir/.agents/skills/$(basename "$skill")"; done
  mkdir -p "$(dirname "$VAULTS")"
  grep -qxF "$dir" "$VAULTS" 2>/dev/null || echo "$dir" >>"$VAULTS"
  bash "$HERE/memoh-up.sh"
  sleep 3
  say "状态"
  git -C "$dir" log --oneline -3
  git -C "$dir" status --short | head -20
  ls "$dir/来源" 2>/dev/null | head
  port=$(sed -n 's/^ *port: *\([0-9]*\).*/\1/p' "$dir/.study/vault.yaml" | head -1)
  curl -s "http://127.0.0.1:${port:-4698}/health"; echo
  ps -eo pid,etime,args | grep -E 'serve_viewer|study-sync' | grep -v grep || true
}

case "${1:-}" in
  install) install_tools ;;
  key) make_key ;;
  vault) [ $# -ge 3 ] || { echo "用法：setup.sh vault <dir> <git-url> [tgz…]" >&2; exit 2; }; shift; setup_vault "$@" ;;
  *) sed -n '2,8p' "$0"; exit 2 ;;
esac
