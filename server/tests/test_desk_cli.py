from pathlib import Path

import pytest

from study_harness import desk_cli


def test_vault_from_current_directory_or_its_parents(tmp_path: Path, monkeypatch):
    (tmp_path / ".study").mkdir()
    (tmp_path / "课程路线").mkdir()
    monkeypatch.chdir(tmp_path / "课程路线")
    assert desk_cli.vault_root(None) == tmp_path.resolve()


def test_outside_a_vault_says_what_to_do(tmp_path: Path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="study-desk <学习库目录>"):
        desk_cli.vault_root(None)
    assert desk_cli.main([str(tmp_path), "--no-browser"]) == 1
    assert "还不是学习库" in capsys.readouterr().out
    assert desk_cli.main([str(tmp_path / "missing"), "--no-browser"]) == 1
    assert "目录不存在" in capsys.readouterr().out
