#!/usr/bin/env bash
# Read-only probe of a Memoh workspace before deploying the study harness.
# Writes nothing except the report file; prints no environment values or credentials.
# Usage (inside the workspace, ideally from a Claude Code ACP session): bash probe.sh [report-path]
set -u
OUT="${1:-memoh-probe.txt}"
exec > >(tee "$OUT") 2>&1

redact() {
  sed -E 's/(sk-ant-[A-Za-z0-9_-]{4})[A-Za-z0-9_-]+/\1<redacted>/g;
          s/((token|key|secret|password|auth)[A-Za-z_]*[=: ]+)[^ ]+/\1<redacted>/Ig'
}
section() { printf '\n===== %s =====\n' "$1"; }
have() { command -v "$1" >/dev/null 2>&1; }
ver() { if have "$1"; then printf '%-10s %s\n' "$1" "$("$@" 2>&1 | head -n1)"; else printf '%-10s missing\n' "$1"; fi; }

section "system"
date -u +%FT%TZ
uname -a
grep -E '^(PRETTY_NAME|VERSION_ID)=' /etc/os-release 2>/dev/null
echo "user: $(id)"
if have sudo && sudo -n true 2>/dev/null; then echo "sudo: passwordless"; else echo "sudo: unavailable"; fi
echo "cpus: $(nproc 2>/dev/null)"
free -h 2>/dev/null | head -n2
echo "pid1: $(tr '\0' ' ' </proc/1/cmdline 2>/dev/null)"

section "paths and storage"
echo "pwd: $(pwd)"
echo "HOME: $HOME"
df -h / "$HOME" "$(pwd)" 2>/dev/null | awk 'NR==1 || !seen[$0]++'
echo "-- non-system mounts (persistent volumes usually show here):"
mount 2>/dev/null | grep -vE ' type (proc|sysfs|cgroup2?|devpts|mqueue|tmpfs|securityfs|debugfs|pstore|bpf|tracefs|configfs|fusectl|hugetlbfs|devtmpfs) ' | redact

section "tools"
ver python3 --version
ver uv --version
ver node --version
ver npm --version
ver git --version
ver ssh -V
ver curl --version
ver claude --version
ver codex --version
ver tailscale version
ver cloudflared --version
for t in apt-get apk systemctl crontab tmux screen nohup setsid; do printf '%-10s %s\n' "$t" "$(have "$t" && echo yes || echo no)"; done
if have uv; then echo "uv python 3.13: $(uv python find 3.13 2>&1 | head -n1)"; fi
if have npm; then echo "-- global npm packages:"; npm ls -g --depth=0 2>/dev/null | tail -n +2; fi

section "agent processes"
ps -eo pid,ppid,etime,args 2>/dev/null | grep -iE 'claude|acp|codex|memoh|agent' | grep -vE 'grep|probe\.sh' | redact
for pid in $(pgrep -f -i 'claude|acp' 2>/dev/null); do
  [ "$pid" = "$$" ] && continue
  echo "-- pid $pid cwd: $(readlink "/proc/$pid/cwd" 2>/dev/null)"
  echo "   env names: $(tr '\0' '\n' <"/proc/$pid/environ" 2>/dev/null | cut -d= -f1 | grep -iE 'claude|anthropic|acp|memoh|proxy|home' | tr '\n' ' ')"
done

section "claude config (names only)"
ls -la "$HOME/.claude" 2>/dev/null
ls "$HOME/.claude/plugins" 2>/dev/null
if [ -f "$HOME/.claude/settings.json" ]; then
  python3 -c 'import json,sys;print("settings.json keys:",sorted(json.load(open(sys.argv[1]))))' "$HOME/.claude/settings.json" 2>&1
fi

section "network (http status, seconds)"
probe_url() {
  if have curl; then
    printf '%-48s %s\n' "$1" "$(curl -sS -o /dev/null -m 10 -w '%{http_code} %{time_total}' "$1" 2>&1 | head -n1)"
  else
    printf '%-48s %s\n' "$1" "$(python3 -c 'import sys,time,urllib.request as u
t=time.time()
try:
  r=u.urlopen(sys.argv[1],timeout=10);print(r.status,round(time.time()-t,2))
except Exception as e:print(type(e).__name__,e)' "$1" 2>&1 | head -n1)"
  fi
}
for u in https://github.com https://api.github.com https://pypi.org/simple/mcp/ \
         https://github.com/astral-sh/python-build-standalone/releases https://registry.npmjs.org/ \
         https://api.anthropic.com https://controlplane.tailscale.com https://login.tailscale.com \
         https://api.cloudflare.com https://www.googleapis.com; do
  probe_url "$u"
done
if have curl; then curl -sS -m 10 https://www.cloudflare.com/cdn-cgi/trace 2>/dev/null | grep -E '^(loc|colo)='; fi

section "capabilities"
echo "/dev/net/tun: $([ -c /dev/net/tun ] && echo present || echo absent)"
python3 - <<'PY' 2>&1
import socket
for host in ("127.0.0.1", "0.0.0.0"):
    s = socket.socket()
    try:
        s.bind((host, 4698)); print(f"bind {host}:4698 ok")
    except OSError as e:
        print(f"bind {host}:4698 failed: {e}")
    finally:
        s.close()
PY
echo "-- listening sockets:"
(ss -ltnp 2>/dev/null || netstat -ltnp 2>/dev/null) | head -n 20
echo "-- env var names hinting at ports/previews:"
env | cut -d= -f1 | grep -iE 'port|url|host|preview|public|memoh|workspace' | sort | tr '\n' ' '; echo

section "done"
echo "report: $(readlink -f "$OUT" 2>/dev/null || echo "$OUT")"
