import os
import subprocess
import time
from types import SimpleNamespace

import pytest

from study_harness import vault_sync

NOTE = """---
id: dot
kind: concept
title: 点积
---

# 点积

## 一句话直觉

两个向量有多同向。

## 我的理解

我自己的话：点积是投影长度乘积。

## AI 审阅

（空）

## 出处

- p.10
"""
REL = "10-概念与定理/点积.md"


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True).stdout.decode("utf-8")


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def read(path):
    return path.read_text(encoding="utf-8")


def pull(repo):
    git(repo, "pull", "--quiet", "--rebase")


def commit_push(repo, message):
    git(repo, "add", "-A")
    git(repo, "commit", "--quiet", "-m", message)
    git(repo, "push", "--quiet")


@pytest.fixture
def repos(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    config = tmp_path / "gitconfig"
    config.write_text("[user]\n\tuseConfigOnly = true\n")  # no guessed identity on any platform
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "--quiet", "--bare", "-b", "main", str(remote))
    device, server = tmp_path / "device", tmp_path / "server"
    git(tmp_path, "clone", "--quiet", str(remote), str(device))
    for repo, name in ((device, "learner"),):
        git(repo, "config", "user.name", name)
        git(repo, "config", "user.email", f"{name}@example.invalid")
    write(device / ".gitattributes", "* text=auto eol=lf\n")
    write(device / ".gitignore", "*.lock\n")
    write(device / REL, NOTE)
    git(device, "add", "-A")
    git(device, "commit", "--quiet", "-m", "seed")
    git(device, "push", "--quiet", "-u", "origin", "main")
    git(tmp_path, "clone", "--quiet", str(remote), str(server))  # no identity: exercises the fallback
    return SimpleNamespace(remote=remote, device=device, server=server)


def test_restore_text_puts_learner_section_back_and_keeps_review():
    new = NOTE.replace("我自己的话：点积是投影长度乘积。", "AI 改写的理解").replace("（空）", "复述准确。")
    fixed, names = vault_sync.restore_text(NOTE, new)
    assert names == ["我的理解"]
    assert "我自己的话：点积是投影长度乘积。" in fixed and "AI 改写的理解" not in fixed
    assert "复述准确。" in fixed


def test_restore_text_reinserts_removed_section_in_place():
    new = NOTE.replace("## 我的理解\n\n我自己的话：点积是投影长度乘积。\n\n", "")
    fixed, names = vault_sync.restore_text(NOTE, new)
    assert names == ["我的理解"]
    assert fixed == NOTE


def test_restore_text_ignores_whitespace_and_untouched_placeholders():
    assert vault_sync.restore_text(NOTE, NOTE.replace("乘积。\n\n## AI", "乘积。\n\n\n## AI")) == (
        NOTE.replace("乘积。\n\n## AI", "乘积。\n\n\n## AI"), [])
    skeleton = "# 新笔记\n\n## 我的理解\n\n%% 用自己的话写…… %%\n\n## AI 审阅\n\n"
    assert vault_sync.restore_text(None, skeleton) == (skeleton, [])


def test_restore_text_resets_ai_written_understanding_in_new_notes_unless_moved():
    new = "# 新笔记\n\n## 我的理解\n\n替学习者写的理解\n\n## AI 审阅\n\n"
    fixed, names = vault_sync.restore_text(None, new)
    assert names == ["我的理解"] and "替学习者写的理解" not in fixed and vault_sync.PLACEHOLDER in fixed
    assert vault_sync.restore_text(None, new, allowed={"替学习者写的理解"}) == (new, [])


def test_once_commits_tutor_edit_restores_learner_section_and_pushes(repos):
    note = repos.server / REL
    write(note, read(note).replace("（空）", "复述准确。").replace("投影长度乘积", "AI 改的"))
    result = vault_sync.run_once(repos.server, force=True)
    assert result["state"] == "ok" and result["committed"] and result["pushed"] and result["ahead"] == 0
    assert [event["sections"] for event in result["restored"]] == [["我的理解"]]
    pull(repos.device)
    text = read(repos.device / REL)
    assert "复述准确。" in text and "投影长度乘积" in text and "AI 改的" not in text
    assert "导师同步" in git(repos.device, "log", "-1", "--format=%s")


def test_once_pulls_learner_edits(repos):
    write(repos.device / REL, read(repos.device / REL).replace("投影长度乘积", "投影长度乘以模长"))
    commit_push(repos.device, "learner")
    result = vault_sync.run_once(repos.server)
    assert result["state"] == "ok" and result["pulled"] and not result["committed"]
    assert "投影长度乘以模长" in read(repos.server / REL)


def test_once_rebases_independent_edits_from_both_sides(repos):
    write(repos.device / REL, read(repos.device / REL).replace("投影长度乘积", "投影长度乘以模长"))
    commit_push(repos.device, "learner")
    write(repos.server / REL, read(repos.server / REL).replace("（空）", "复述准确。"))
    result = vault_sync.run_once(repos.server, force=True)
    assert result["state"] == "ok" and result["pulled"] and result["pushed"]
    assert result.get("restored", []) == []
    pull(repos.device)
    text = read(repos.device / REL)
    assert "投影长度乘以模长" in text and "复述准确。" in text


def test_conflict_saves_server_version_to_a_branch_and_keeps_syncing(repos):
    write(repos.device / REL, read(repos.device / REL).replace("有多同向", "夹角余弦乘模长"))
    commit_push(repos.device, "learner")
    write(repos.server / REL, read(repos.server / REL).replace("有多同向", "方向的一致程度"))
    result = vault_sync.run_once(repos.server, force=True)
    assert result["state"] == "ok" and result["conflict_files"] == [REL]
    branch = result["conflicts"][-1]["branch"]
    assert branch.startswith("conflict/") and not (repos.server / ".git" / "rebase-merge").exists()
    assert "方向的一致程度" in git(repos.remote, "show", f"{branch}:{REL}")
    assert "夹角余弦乘模长" in read(repos.server / REL) and git(repos.server, "status", "--porcelain") == ""
    notices = vault_sync.take_notices(repos.server)
    assert len(notices) == 1 and REL in notices[0] and branch in notices[0]
    assert vault_sync.take_notices(repos.server) == []
    write(repos.device / REL, read(repos.device / REL).replace("投影长度乘积", "投影长度乘以模长"))
    commit_push(repos.device, "learner again")
    assert vault_sync.run_once(repos.server)["pulled"] and "投影长度乘以模长" in read(repos.server / REL)


def test_staged_rename_keeps_learner_text(repos):
    moved = "10-概念与定理/内积.md"
    git(repos.server, "mv", REL, moved)
    result = vault_sync.run_once(repos.server, force=True)
    assert result["state"] == "ok" and result["pushed"] and result.get("restored", []) == []
    pull(repos.device)
    assert not (repos.device / REL).exists() and "投影长度乘积" in read(repos.device / moved)


def test_restore_text_handles_duplicates_and_missing_headings():
    fixed, names = vault_sync.restore_text(NOTE, NOTE + "\n## 我的理解\n\n替学习者写的\n")
    assert names == ["我的理解"] and "替学习者写的" not in fixed and fixed.count("## 我的理解") == 1
    fixed, names = vault_sync.restore_text(NOTE, "全部改写")
    assert names == ["我的理解"] and fixed.startswith("全部改写\n\n## 我的理解\n\n我自己的话")
    fixed, names = vault_sync.restore_text(NOTE, "---\nid: dot\n---")
    assert fixed.startswith("---\nid: dot\n---\n\n## 我的理解\n\n")
    fixed, names = vault_sync.restore_text(None, "# 新\n\n## 我的解答\n\n甲\n\n## 我的解答\n\n乙\n")
    assert names == ["我的解答"] and "甲" not in fixed and "乙" not in fixed


def test_long_offline_is_reported_once(tmp_path):
    (tmp_path / ".git").mkdir()
    vault_sync._write_status(tmp_path, {"state": "offline", "message": "ssh: connect timed out", "last_ok": "2026-10-21T09:50:00+08:00"})
    assert vault_sync.take_notices(tmp_path) == []  # 10 minutes is a blip
    vault_sync._write_status(tmp_path, {"state": "offline", "last_ok": "2026-10-21T09:00:00+08:00"})
    first = vault_sync.take_notices(tmp_path)
    assert len(first) == 1 and "同步中断" in first[0]
    assert vault_sync.take_notices(tmp_path) == []
    assert len(vault_sync.take_notices(tmp_path, repeat=True)) == 1


def test_once_waits_while_files_are_still_changing(repos):
    write(repos.server / REL, read(repos.server / REL).replace("（空）", "写到一半"))
    result = vault_sync.run_once(repos.server, quiet=60)
    assert result["state"] == "waiting" and git(repos.server, "status", "--porcelain").strip()
    past = time.time() - 120
    os.utime(repos.server / REL, (past, past))
    assert vault_sync.run_once(repos.server, quiet=60)["committed"]


def test_once_restores_a_deleted_note_holding_learner_text(repos):
    (repos.server / REL).unlink()
    result = vault_sync.run_once(repos.server, force=True)
    assert result["state"] == "ok" and not result["committed"]
    assert read(repos.server / REL) == NOTE
    assert [event["sections"] for event in result["restored"]] == [["整篇笔记"]]


def test_notices_are_shown_once(repos):
    write(repos.server / REL, read(repos.server / REL).replace("投影长度乘积", "AI 改的"))
    vault_sync.run_once(repos.server, force=True)
    first = vault_sync.take_notices(repos.server)
    assert len(first) == 1 and REL in first[0] and "我的理解" in first[0]
    assert vault_sync.take_notices(repos.server) == []


def test_cli_once_is_silent_and_succeeds_outside_a_repo(tmp_path, capsys):
    assert vault_sync.main(["once", "--root", str(tmp_path)]) == 0
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize('early', [False, True])
def test_loop_syncs_at_once_when_requested(tmp_path, monkeypatch, early):
    root = tmp_path / 'vault'
    (root / '.git').mkdir(parents=True)
    calls = []

    def fake_run_once(_root, *, force=False, quiet=20.0, timeout=60):
        calls.append(force)
        if len(calls) == 2:
            raise KeyboardInterrupt  # leave the loop
        return {'state': 'ok'}

    monkeypatch.setattr(vault_sync, 'run_once', fake_run_once)
    monkeypatch.setattr(vault_sync.signal, 'signal', lambda *args: None)
    monkeypatch.setattr(vault_sync.time, 'sleep', lambda seconds: vault_sync.request(root))
    if early:  # requested while the loop was not running yet
        vault_sync.request(root)
    with pytest.raises(KeyboardInterrupt):
        vault_sync.loop(root, interval=600)
    assert calls == [early, True]
    assert not (root / '.git' / vault_sync.REQUEST_NAME).exists()


def test_loop_retries_busy_forced_sync_without_losing_request(tmp_path, monkeypatch):
    root = tmp_path / 'vault'
    (root / '.git').mkdir(parents=True)
    vault_sync.request(root)
    calls, sleeps = [], []
    clock = [0.0]

    def fake_run_once(_root, *, force=False, quiet=20.0, timeout=60):
        calls.append(force)
        if len(calls) == 3:
            raise KeyboardInterrupt
        return {'state': 'busy'} if len(calls) == 1 else {'state': 'ok'}

    def sleep(seconds):
        sleeps.append(seconds)
        clock[0] += seconds

    monkeypatch.setattr(vault_sync, 'run_once', fake_run_once)
    monkeypatch.setattr(vault_sync.signal, 'signal', lambda *args: None)
    monkeypatch.setattr(vault_sync.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(vault_sync.time, 'sleep', sleep)
    with pytest.raises(KeyboardInterrupt):
        vault_sync.loop(root, interval=60)
    assert calls == [True, True, False]
    assert len(sleeps) == 61  # retry after 1 second, normal interval after success
