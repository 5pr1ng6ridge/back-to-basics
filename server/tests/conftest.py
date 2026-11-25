"""Shared fixtures. Feature-specific fixtures belong in the feature's own test file."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from study_harness import context, store

STRANG_PDF = Path(__file__).resolve().parents[3] / "线性代数导论-Gilbert Strang.pdf"


@pytest.fixture(autouse=True)
def _isolate(monkeypatch, tmp_path):
    context.reset_for_tests()
    monkeypatch.delenv("STUDY_ROOT", raising=False)
    monkeypatch.setenv("STUDY_NOW", "2026-10-21T10:00:00+08:00")
    monkeypatch.chdir(tmp_path)
    yield
    context.reset_for_tests()


SAMPLE_INDEX = {
    "v": 1,
    "id": "demo-book",
    "pdf": "来源/demo-book.pdf",
    "page_count": 120,
    "labels": [
        {"pdf": [1, 4], "style": "none"},
        {"pdf": [5, 20], "style": "roman", "start": 1},
        {"pdf": [21, 120], "style": "arabic", "start": 1},
    ],
    "toc": [
        {"title": "第 1 章 向量引论", "level": 1, "pdf": 21},
        {"title": "1.1 向量与线性组合", "level": 2, "pdf": 22},
        {"title": "1.2 长度与点积", "level": 2, "pdf": 32},
        {"title": "第 2 章 线性方程组的求解", "level": 1, "pdf": 60},
        {"title": "2.3 消元的矩阵表示", "level": 2, "pdf": 95},
    ],
    "render": {"long_edge": 1600, "gray": True, "crop": True},
    "pages": {},
}


@pytest.fixture
def vault(tmp_path) -> context.Study:
    """A minimal layout-2 vault: course 'demo' with library material 'demo-book'."""
    root = tmp_path / "vault"
    (root / ".study").mkdir(parents=True)
    for d in ("01-日志", "10-概念与定理", "20-方法与习题", "30-衍生与拓展", "40-课程", "来源"):
        (root / d).mkdir()
    store.write_yaml(
        root / ".study" / "vault.yaml",
        {
            "v": 1,
            "folders": {
                "concept": "10-概念与定理", "theorem": "10-概念与定理", "definition": "10-概念与定理",
                "method": "20-方法与习题", "exercise": "20-方法与习题",
                "connection": "30-衍生与拓展", "extension": "30-衍生与拓展", "application": "30-衍生与拓展",
                "log": "01-日志", "course": "40-课程", "sources": "来源",
            },
            "home": "00-home.md",
        },
    )
    cdir = root / ".study" / "demo"
    store.write_yaml(
        cdir / "course.yaml",
        {
            "v": 1, "id": "demo", "title": "演示课程", "language": "zh", "rigor": "undergrad",
            "materials": [{"id": "demo-book", "type": "pdf", "title": "演示教材", "short": "Demo",
                           "pdf": "来源/demo-book.pdf"}],
            "created": "2026-10-21",
        },
    )
    # Layout 2: materials live in the vault-level library and may be shared by courses.
    store.write_json(root / ".study" / "library" / "demo-book" / "index.json",
                     {**SAMPLE_INDEX, "title": "演示教材", "short": "Demo"})
    study = context.open_root(root)
    return study


@pytest.fixture
def course(vault) -> context.Course:
    return vault.course("demo")


@pytest.fixture
def strang_pdf() -> Path:
    if not STRANG_PDF.is_file():
        pytest.skip("Strang PDF not available")
    return STRANG_PDF


def pytest_configure(config):
    os.environ.setdefault("PYTHONUTF8", "1")
