"""Git sync for a server-hosted vault: commit tutor edits, pull learner edits, push.

The learner's sections (我的理解 / 我的解答) are written on the learner's devices and
arrive through git. Any uncommitted change to them on the server therefore came from an
agent editing files directly; before each commit they are restored from HEAD and the
event is recorded so the next hook can tell the tutor.

    study-sync once [--root R] [--force]      one cycle; silent, always exits 0 (safe as a Codex Stop hook)
    study-sync loop [--root R] [--interval 60]
    study-sync status [--root R]

State lives in <vault>/.git/study-sync.json, so it never travels with the repo. Touching
<vault>/.git/study-sync.request makes a running loop sync at once (the Memoh turn-end hook).
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from . import paths, store

log = logging.getLogger("study_harness.sync")

STATUS_NAME = "study-sync.json"
REQUEST_NAME = "study-sync.request"
PLACEHOLDER = "%% 用自己的话写…… %%"
_KEEP_EVENTS = 30


class GitError(RuntimeError):
    pass


# ---------------------------------------------------------------- status (stdlib only; hooks read it)

def status_path(root: Path) -> Path:
    return Path(root) / ".git" / STATUS_NAME


def read_status(root: Path) -> dict:
    path = status_path(root)
    return (store.read_json(path, {}) or {}) if path.is_file() else {}


def _write_status(root: Path, fields: dict, events: list[dict] | None = None, conflict: dict | None = None) -> dict:
    path = status_path(root)
    with store.file_lock(path, timeout=2):
        data = store.read_json(path, {}) or {}
        data.update(fields, v=1, at=paths.now_iso())
        if data.get("state") == "ok":
            data.pop("notified", None)  # a later problem, even an identical one, is news again
        if events:
            data["restored"] = [*data.get("restored", []), *events][-_KEEP_EVENTS:]
        if conflict:
            data["conflicts"] = [*data.get("conflicts", []), conflict][-_KEEP_EVENTS:]
        store.write_json(path, data)
    return data


def _stale(data: dict, minutes: float = 30) -> bool:
    try:
        last = datetime.fromisoformat(data["last_ok"])
    except (KeyError, TypeError, ValueError):
        return True
    return (paths.now() - last).total_seconds() > minutes * 60


def take_notices(root: Path, *, repeat: bool = False) -> list[str]:
    """Lines for the tutor about sync problems, saved conflicts and restorations.

    An ongoing problem is reported once per distinct state (repeat=True, used at session start,
    reports it again while it lasts); conflicts and restorations are reported once.
    """
    path = status_path(root)
    if not path.is_file():
        return []
    with store.file_lock(path, timeout=0.3):
        data = store.read_json(path, {}) or {}
        lines, state = [], data.get("state")
        problem = {
            "conflict": f"conflict:{data.get('conflict_files')}",
            "error": f"error:{data.get('message')}",
            "push-failed": f"push-failed:{data.get('message')}",
            "offline": "offline" if _stale(data) else None,
        }.get(state)
        if problem and (repeat or data.get("notified") != problem):
            if state == "conflict":
                files = "、".join(data.get("conflict_files") or []) or "（见 git status）"
                lines.append(f"笔记同步冲突：{files}。服务器上的修改已提交但暂时无法另存，稍后会重试；"
                             "不要自行运行 git，请告诉学习者。")
            else:
                lines.append(f"笔记同步中断：{data.get('message') or state}。服务器上的修改暂未送到学习者设备，"
                             "学习者的新笔记也暂未同步过来；请告诉学习者。")
        for event in data.get("conflicts", []):
            if not event.get("seen"):
                lines.append(f"笔记同步冲突：{'、'.join(event['files'])}。学习者设备和服务器改了同一处，"
                             f"服务器已改用学习者的版本，服务器原来的修改另存在 GitHub 分支 {event['branch']}。"
                             "请告诉学习者；如需保留服务器那一版的内容，按学习者的意见用 study 工具重新写入，不要自行运行 git。")
                event["seen"] = True
        unseen = [event for event in data.get("restored", []) if not event.get("seen")]
        if unseen:
            items = "；".join(f"{e['path']}（{'、'.join(e['sections'])}）" for e in unseen[-5:])
            lines.append(f"同步时检测到受保护段落被直接改写，已从学习者版本恢复：{items}。"
                         "「我的理解」「我的解答」只能由学习者填写，审阅意见写进「AI 审阅」。")
            for event in unseen:
                event["seen"] = True
        if lines:
            data["notified"] = problem or data.get("notified")
            store.write_json(path, data)
    return lines


# ---------------------------------------------------------------- protected sections

def _layout(text: str):
    from .notes import _FM, _split_body  # lazy: notes pulls in the MCP SDK
    front = _FM.match(text)
    head = text[:front.end()] if front else ""
    preamble, sections = _split_body(text[front.end():] if front else text)
    return head, preamble, list(sections)


def _body(raw: str) -> str:
    from .notes import _content
    return _content(raw).replace("\r\n", "\n").strip()


def _learner_text(raw: str) -> str:
    from .notes import _PLACEHOLDER
    return _PLACEHOLDER.sub("", _body(raw)).strip()


def protected_texts(text: str) -> set[str]:
    from .notes import PROTECTED
    return {_learner_text(raw) for name, raw in _layout(text)[2] if name in PROTECTED and _learner_text(raw)}


def restore_text(old: str | None, new: str, allowed: set[str] = frozenset()) -> tuple[str, list[str]]:
    """Return `new` with protected sections put back to `old`, plus the names that changed.

    old=None means the file is new: learner text in it is reset to the placeholder unless it
    is in `allowed` (text moved from a deleted note).
    """
    from .notes import PROTECTED
    old_sections = _layout(old)[2] if old is not None else []
    head, preamble, sections = _layout(new)
    restored = []
    for name in sorted(PROTECTED):
        before = [raw for key, raw in old_sections if key == name]
        where = [i for i, (key, _) in enumerate(sections) if key == name]
        if not before:  # every learner-looking copy of a section the learner never had is agent-written
            changed = False
            for i in where:
                text = _learner_text(sections[i][1])
                if text and text not in allowed:
                    sections[i] = (name, f"## {name}\n\n{PLACEHOLDER}\n\n")
                    changed = True
            if changed:
                restored.append(name)
            continue
        if [_body(sections[i][1]) for i in where] == [_body(raw) for raw in before]:
            continue
        if where:  # put the learner's copies where the first current copy is, drop the rest
            index = where[0]
            for i in reversed(where):
                del sections[i]
        else:  # removed: re-insert after the section that preceded it
            names = [key for key, _ in old_sections]
            previous = names[names.index(name) - 1] if names.index(name) > 0 else None
            after = next((i for i, (key, _) in enumerate(sections) if key == previous), None)
            index = 0 if previous is None else (after + 1 if after is not None else len(sections))
        sections[index:index] = [(name, raw) for raw in before]
        restored.append(name)
    if not restored:
        return new, []
    prefix = head + preamble
    if sections and prefix and not prefix.endswith("\n"):
        prefix += "\n\n"  # a heading must start its own line (also closes a bare frontmatter)
    for i in range(len(sections) - 1):  # a span followed by another heading must end its line
        if not sections[i][1].endswith("\n"):
            sections[i] = (sections[i][0], sections[i][1] + "\n\n")
    return prefix + "".join(raw for _, raw in sections), restored


# ---------------------------------------------------------------- git plumbing

def _git(root: Path, *args: str, check: bool = True, timeout: float = 60) -> subprocess.CompletedProcess:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_MERGE_AUTOEDIT": "no"}
    result = subprocess.run(["git", "-C", str(root), "-c", "core.quotepath=false", *args],
                            capture_output=True, env=env, timeout=timeout, stdin=subprocess.DEVNULL)
    if check and result.returncode != 0:
        message = result.stderr.decode("utf-8", "replace").strip() or result.stdout.decode("utf-8", "replace").strip()
        raise GitError(f"git {args[0]}: {message[-400:]}")
    return result


def _out(result: subprocess.CompletedProcess) -> str:
    return result.stdout.decode("utf-8", "replace")


def _changes(root: Path) -> list[tuple[str, str]]:
    raw = _out(_git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all")).split("\0")
    entries, i = [], 0
    while i < len(raw):
        entry = raw[i]
        i += 1
        if len(entry) < 4:
            continue
        if entry[0] in "RC":
            i += 1  # the source path follows a rename/copy
        entries.append((entry[:2], entry[3:]))
    return entries


def _head_text(root: Path, rel: str) -> str | None:
    result = _git(root, "show", f"HEAD:{rel}", check=False)
    return result.stdout.decode("utf-8", "replace") if result.returncode == 0 else None


def _read(path: Path) -> str | None:
    try:
        return store.read_text(path)
    except (OSError, UnicodeDecodeError):
        return None


def guard(root: Path) -> list[dict]:
    """Restore protected sections changed in the working tree; return events."""
    if _git(root, "rev-parse", "--verify", "--quiet", "HEAD", check=False).returncode != 0:
        return []
    # Unstage first: a staged rename would hide its source path, so the moved learner text
    # would look agent-written. Unstaged, it shows as a deletion plus a new file.
    _git(root, "reset", "--quiet")
    changes = [(xy, rel) for xy, rel in _changes(root) if rel.endswith(".md")]
    deleted = [rel for xy, rel in changes if "D" in xy]
    added = [rel for xy, rel in changes if xy == "??" or "A" in xy]
    modified = [rel for xy, rel in changes if rel not in deleted and rel not in added]
    moved: set[str] = set()
    for rel in deleted:
        moved |= protected_texts(_head_text(root, rel) or "")
    present: set[str] = set()
    events = []
    for rel in modified + added:
        path = root / rel
        old = _head_text(root, rel) if rel in modified else None
        with store.file_lock(path, timeout=5):
            new = _read(path)
            if new is None:
                continue
            fixed, names = restore_text(old, new, allowed=moved)
            if names:
                store.atomic_write_text(path, fixed)
                events.append({"at": paths.now_iso(), "path": rel, "sections": names, "seen": False})
            present |= protected_texts(fixed)
    for rel in deleted:
        lost = protected_texts(_head_text(root, rel) or "") - present
        if lost:
            _git(root, "checkout", "HEAD", "--", rel)
            events.append({"at": paths.now_iso(), "path": rel, "sections": ["整篇笔记"], "seen": False})
    for event in events:
        log.warning("restored protected sections: %s %s", event["path"], event["sections"])
    return events


def _counts(root: Path, upstream: str) -> tuple[int, int]:
    ahead, behind = _out(_git(root, "rev-list", "--left-right", "--count", f"HEAD...{upstream}")).split()
    return int(ahead), int(behind)


def _identity(root: Path) -> list[str]:
    """Commit and rebase both need a committer; fall back when the repo has none configured."""
    if _git(root, "config", "user.email", check=False).returncode == 0:
        return []
    return ["-c", "user.name=study-sync", "-c", "user.email=study-sync@localhost"]


def _commit(root: Path, paths_changed: list[str]) -> str:
    identity = _identity(root)
    listed = "\n".join(f"- {p}" for p in paths_changed[:20]) + ("\n- …" if len(paths_changed) > 20 else "")
    message = f"导师同步：{len(paths_changed)} 个文件\n\n{listed}\n"
    _git(root, *identity, "commit", "--quiet", "--no-verify", "-m", message)
    return _out(_git(root, "rev-parse", "--short", "HEAD")).strip()


# ---------------------------------------------------------------- one cycle

def run_once(root: Path, *, force: bool = False, quiet: float = 20.0, timeout: float = 60) -> dict:
    """Commit, pull and push once. Returns the status written to .git/study-sync.json."""
    root = Path(root)
    if not (root / ".git").is_dir():
        return {"state": "not-repo"}
    try:
        with store.file_lock(root / ".git" / "study-sync", timeout=0.2):
            return _cycle(root, force, quiet, timeout)
    except TimeoutError:
        return {"state": "busy"}


def _cycle(root: Path, force: bool, quiet: float, timeout: float) -> dict:
    git_dir = root / ".git"
    if any((git_dir / name).exists() for name in ("rebase-merge", "rebase-apply", "MERGE_HEAD")):
        return _write_status(root, {"state": "conflict", "message": "仓库处于未完成的合并或变基状态，需人工处理。"})
    top = Path(_out(_git(root, "rev-parse", "--show-toplevel")).strip())
    if top.resolve() != root.resolve():
        return _write_status(root, {"state": "error", "message": f"学习库须是 git 仓库根目录（当前仓库根：{top}）。"})
    branch = _out(_git(root, "symbolic-ref", "--short", "HEAD")).strip()
    upstream = f"origin/{branch}"
    result = {"state": "ok", "message": "", "branch": branch, "committed": None, "pulled": False,
              "pushed": False, "conflict_files": []}
    events: list[dict] = []
    conflict = None
    changes = _changes(root)
    if changes:
        newest = max(((root / rel).stat().st_mtime for _, rel in changes if (root / rel).exists()), default=0.0)
        if not force and time.time() - newest < quiet:
            return _write_status(root, {**result, "state": "waiting", "message": "笔记仍在修改，稍后提交。"})
        events = guard(root)
        _git(root, "add", "-A")
        staged = [line for line in _out(_git(root, "diff", "--cached", "--name-only", "-z")).split("\0") if line]
        if staged:
            result["committed"] = _commit(root, staged)
    try:
        _git(root, "fetch", "--quiet", "origin", timeout=timeout)
    except (GitError, subprocess.TimeoutExpired) as exc:
        return _write_status(root, {**result, "state": "offline", "message": str(exc)[:300]}, events)
    has_upstream = _git(root, "rev-parse", "--verify", "--quiet", upstream, check=False).returncode == 0
    if has_upstream:
        ahead, behind = _counts(root, upstream)
        if behind and not ahead:
            _git(root, "merge", "--ff-only", "--quiet", upstream)
            result["pulled"] = True
        elif behind:
            rebased = _git(root, *_identity(root), "rebase", "--quiet", upstream, check=False)
            if rebased.returncode != 0:
                files = [f for f in _out(_git(root, "diff", "--name-only", "--diff-filter=U", "-z", check=False)).split("\0") if f]
                _git(root, "rebase", "--abort", check=False)
                if not files:
                    message = rebased.stderr.decode("utf-8", "replace").strip()[-300:]
                    return _write_status(root, {**result, "state": "error", "message": f"变基失败：{message}"}, events)
                saved = _save_conflict(root, upstream, timeout)
                if not saved:  # keep the server commits; retry next cycle
                    return _write_status(root, {**result, "state": "conflict", "conflict_files": files,
                                                "message": "学习者设备与服务器改了同一处内容。"}, events)
                result["conflict_files"] = files
                conflict = {"at": paths.now_iso(), "files": files, "branch": saved, "seen": False}
            result["pulled"] = True
        ahead, behind = _counts(root, upstream)
    else:
        ahead, behind = (1, 0) if _git(root, "rev-parse", "--verify", "--quiet", "HEAD", check=False).returncode == 0 else (0, 0)
    if ahead:
        pushed = _git(root, "push", "--quiet", "origin", f"HEAD:refs/heads/{branch}", check=False, timeout=timeout)
        if pushed.returncode == 0:
            result["pushed"] = True
            _git(root, "fetch", "--quiet", "origin", check=False, timeout=timeout)
            ahead, behind = _counts(root, upstream)
        else:
            result.update(state="push-failed", message=pushed.stderr.decode("utf-8", "replace").strip()[-300:])
    result.update(ahead=ahead, behind=behind)
    stamp = paths.now_iso()
    if result["pulled"]:
        result["last_pull"] = stamp
    if result["pushed"]:
        result["last_push"] = stamp
    if result["state"] == "ok":
        result["last_ok"] = stamp
    return _write_status(root, result, events, conflict)


def _save_conflict(root: Path, upstream: str, timeout: float) -> str | None:
    """Push the server's unpushed commits to a branch, then take the learner's version.

    The learner's devices stay the source of truth and sync keeps flowing; nothing of the
    server's is lost, it is one branch away. Returns the branch, or None to retry later.
    """
    if _changes(root):  # files changed during the fetch; commit them first, next cycle
        return None
    sha = _out(_git(root, "rev-parse", "--short", "HEAD")).strip()
    name = f"conflict/{paths.now().strftime('%Y%m%d-%H%M%S')}-{sha}"
    if _git(root, "push", "--quiet", "origin", f"HEAD:refs/heads/{name}", check=False, timeout=timeout).returncode != 0:
        return None
    _git(root, "reset", "--quiet", "--hard", upstream)
    log.warning("conflict: server commits saved to %s, took %s", name, upstream)
    return name


def request(root: Path) -> None:
    """Ask the running `study-sync loop` for an immediate cycle (it checks every second)."""
    (Path(root) / ".git" / REQUEST_NAME).touch()


def _take_request(root: Path) -> bool:
    try:
        (root / ".git" / REQUEST_NAME).unlink()
        return True
    except FileNotFoundError:
        return False


def loop(root: Path, interval: float = 60.0, quiet: float = 20.0) -> None:
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    force = _take_request(root)
    while not stopping:
        result = {}
        try:
            result = run_once(root, force=force, quiet=quiet)
            if result.get("state") not in {"ok", "waiting", "busy"} or result.get("committed") or result.get("pulled"):
                log.info("%s committed=%s pulled=%s pushed=%s %s", result.get("state"), result.get("committed"),
                         result.get("pulled"), result.get("pushed"), result.get("message", ""))
        except Exception:
            log.exception("sync cycle failed")
        # Another sync may have scanned before this turn ended. Keep the forced
        # request and retry shortly once its lock is released.
        force = force and result.get("state") == "busy"
        deadline = time.monotonic() + (1 if force else interval)
        while not stopping and time.monotonic() < deadline:
            if _take_request(root):  # a turn just ended: commit now instead of waiting for quiet
                force = True
                break
            time.sleep(1)


# ---------------------------------------------------------------- CLI

def _root(value: str | None) -> Path | None:
    if value:
        return paths.to_native(value).resolve()
    if os.environ.get("STUDY_ROOT"):
        return paths.to_native(os.environ["STUDY_ROOT"]).resolve()
    return paths.find_root(Path.cwd())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="study-sync", description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["once", "loop", "status"])
    parser.add_argument("--root", help="学习库根目录（默认 $STUDY_ROOT 或从当前目录向上查找）")
    parser.add_argument("--force", action="store_true", help="不等待笔记静止，立即提交")
    parser.add_argument("--interval", type=float, default=60.0)
    parser.add_argument("--quiet", type=float, default=20.0, help="最后一次修改后至少等待的秒数")
    parser.add_argument("--json", action="store_true", help="once 时把结果打印到 stdout")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.command == "loop" else logging.WARNING,
                        format="%(asctime)s %(levelname)s %(message)s", stream=sys.stderr)
    if args.command == "once":
        # Runs as a Codex Stop hook: never print unless asked, never fail the hook.
        root = None
        try:
            root = _root(args.root)
            result = run_once(root, force=args.force, quiet=args.quiet) if root else {"state": "not-vault"}
        except BaseException as exc:  # noqa: BLE001
            result = {"state": "error", "message": str(exc)[:300]}
            try:
                if root:
                    _write_status(root, result)
            except Exception:
                pass
        if args.json:
            print(json.dumps(result, ensure_ascii=False))
        return 0
    root = _root(args.root)
    if root is None:
        print("找不到学习库；用 --root 指定。", file=sys.stderr)
        return 2
    if args.command == "status":
        print(json.dumps(read_status(root), ensure_ascii=False, indent=1))
        return 0
    loop(root, args.interval, args.quiet)
    return 0


if __name__ == "__main__":
    sys.exit(main())
