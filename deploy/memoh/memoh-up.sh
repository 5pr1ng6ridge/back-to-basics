#!/usr/bin/env bash
# Bring up the study services in a Memoh workspace. Idempotent and quiet, so every trigger
# can call it: the Memoh WorkspaceStart hook, the study-mcp wrapper and Codex SessionStart.
#   - /etc/codex/requirements.toml: Codex managed hooks (trusted by policy; / may not persist)
#   - openssh-client for the vault's deploy key
#   - per registered vault: the lesson viewer and the note sync loop
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
HARNESS=$(cd "$HERE/../.." && pwd)
STATE=${STUDY_MEMOH_STATE:-/data/.local/state/study-memoh}
VAULTS=${STUDY_MEMOH_VAULTS:-/data/.config/study-memoh/vaults}
BIN=/data/.local/bin
PY=/data/.local/share/uv/tools/study-harness/bin/python
mkdir -p "$STATE"
exec 9>"$STATE/up.lock"
flock -n 9 || exit 0
log() { printf '%s %s\n' "$(date -u +%FT%TZ)" "$*" >>"$STATE/up.log"; }
ancestry() {  # comm names from our parent up to init, to see which runner started us
  local pid=$PPID chain=""
  while [ "${pid:-0}" -gt 1 ]; do
    chain="$chain<$(cat "/proc/$pid/comm" 2>/dev/null)"
    pid=$(awk '{print $4}' "/proc/$pid/stat" 2>/dev/null)
  done
  printf '%s' "$chain"
}
log "run trigger=${STUDY_UP_TRIGGER:-manual} parents=$(ancestry) cgroup=$(tr '\n' ' ' </proc/self/cgroup)"

if ! cmp -s "$HERE/requirements.toml" /etc/codex/requirements.toml 2>/dev/null; then
  if sudo -n install -D -m 644 "$HERE/requirements.toml" /etc/codex/requirements.toml 2>>"$STATE/up.log"; then
    log "wrote /etc/codex/requirements.toml"
  else
    log "cannot write /etc/codex/requirements.toml"
  fi
fi
if ! command -v ssh >/dev/null 2>&1; then  # the image ships without an apt index
  { sudo -n apt-get install -y -qq openssh-client || { sudo -n apt-get update -qq && sudo -n apt-get install -y -qq openssh-client; }; } \
    >>"$STATE/up.log" 2>&1 && log "installed openssh-client"
fi

alive() {  # pidfile, text that must appear in the process command line
  [ -f "$1" ] || return 1
  local pid; pid=$(cat "$1")
  kill -0 "$pid" 2>/dev/null && tr '\0' ' ' <"/proc/$pid/cmdline" 2>/dev/null | grep -qF -- "$2"
}
spawn() {  # name, match, command...
  local name=$1 match=$2; shift 2
  alive "$STATE/$name.pid" "$match" && return 0
  setsid nohup "$@" >>"$STATE/$name.log" 2>&1 </dev/null 9>&- &  # fd 9 is our lock: daemons must not hold it
  local pid=$!
  echo "$pid" >"$STATE/$name.pid"
  # Memoh's hook runner ends the hook's process tree; on cgroup v2 move the daemon to the
  # root cgroup so it outlives the hook (harmless elsewhere).
  if [ -w /sys/fs/cgroup/cgroup.procs ] || sudo -n true 2>/dev/null; then
    echo "$pid" | sudo -n tee /sys/fs/cgroup/cgroup.procs >/dev/null 2>&1 && moved=" root-cgroup" || moved=""
  fi
  log "started $name (pid $pid${moved:-})"
}

[ -f "$VAULTS" ] || exit 0
while IFS= read -r vault; do
  [ -n "$vault" ] && [ -d "$vault/.study" ] || continue
  key=$(printf '%s' "$vault" | tr -c 'A-Za-z0-9' '_')
  spawn "viewer$key" "serve_viewer.py $vault" "$PY" -I "$HARNESS/scripts/serve_viewer.py" "$vault"
  [ -d "$vault/.git" ] && spawn "sync$key" "study-sync loop --root $vault" "$BIN/study-sync" loop --root "$vault"
done <"$VAULTS"
exit 0
