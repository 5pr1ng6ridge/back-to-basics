import json
import multiprocessing as mp
from pathlib import Path

import pytest

from study_harness import labels, paths, schemas, store
from tests.conftest import SAMPLE_INDEX


def test_printed_pdf_roundtrip_arabic_and_roman():
    assert labels.printed_to_pdf(SAMPLE_INDEX, 78) == 98
    assert labels.printed_to_pdf(SAMPLE_INDEX, "78") == 98
    assert labels.pdf_to_printed(SAMPLE_INDEX, 98) == "78"
    assert labels.printed_to_pdf(SAMPLE_INDEX, "xii") == 16
    assert labels.pdf_to_printed(SAMPLE_INDEX, 16) == "xii"
    assert labels.pdf_to_printed(SAMPLE_INDEX, 2) is None
    for pdf in range(5, 121):
        assert labels.printed_to_pdf(SAMPLE_INDEX, labels.pdf_to_printed(SAMPLE_INDEX, pdf)) == pdf
    with pytest.raises(ValueError):
        labels.printed_to_pdf(SAMPLE_INDEX, 500)


def test_sections_and_links():
    assert labels.parse_section("2.3 消元的矩阵表示") == "2.3"
    assert labels.parse_section("第 2 章 线性方程组的求解") == "2"
    assert labels.parse_section("第2章 线性方程组的求解") == "2"
    assert labels.parse_section("3.1向量空间") == "3.1"
    assert labels.parse_section("6.2' 矩阵对角化") == "6.2"
    assert labels.parse_section("2.10 习题") == "2.10"
    assert labels.parse_section("1998 年版前言") is None
    assert labels.section_for_pdf(SAMPLE_INDEX, 98) == "2.3"
    assert labels.section_for_pdf(SAMPLE_INDEX, 61) == "2"
    m = {"id": "demo-book", "short": "Demo", "pdf": "来源/demo-book.pdf"}
    assert labels.cite_label(m, SAMPLE_INDEX, 78) == "Demo §2.3 p.78"
    assert labels.obsidian_link(m, SAMPLE_INDEX, 78) == "[[demo-book.pdf#page=98|Demo §2.3 p.78]]"


def test_sanitize_and_git_bash_paths():
    assert paths.sanitize_filename('a/b:c*?"<>|#^[x]') == "a b c x"
    assert paths.sanitize_filename("CON") == "_CON"
    assert paths.sanitize_filename("消元法. ") == "消元法"
    import os

    if os.name == "nt":
        assert paths.to_native("/c/Users/x").as_posix() == "C:/Users/x"


def _append_many(p: str, tag: int) -> None:
    for i in range(50):
        store.append_jsonl(Path(p), {"tag": tag, "i": i})


def test_jsonl_concurrent_appends(tmp_path):
    p = tmp_path / "a.jsonl"
    procs = [mp.Process(target=_append_many, args=(str(p), t)) for t in range(3)]
    for pr in procs:
        pr.start()
    for pr in procs:
        pr.join()
    rows = store.read_jsonl(p)
    assert len(rows) == 150


def test_atomic_write_and_yaml(tmp_path):
    p = tmp_path / "x" / "c.yaml"
    store.write_yaml(p, {"title": "线性代数", "list": [1, 2]})
    assert store.read_yaml(p) == {"title": "线性代数", "list": [1, 2]}
    assert "线性代数" in p.read_text(encoding="utf-8")
    store.write_json(tmp_path / "j.json", {"a": "中"})
    assert json.loads((tmp_path / "j.json").read_text(encoding="utf-8")) == {"a": "中"}


def test_schemas_load():
    assert schemas.validate_state("index", SAMPLE_INDEX) == []
    assert schemas.validate_widget("quiz", {"v": 1, "id": "q1", "prompt": "x", "kind": "mcq"})  # needs choices
    assert schemas.validate_widget("nope", {})


def test_prefixed_labels_for_restarting_volumes():
    index = {"page_count": 40, "labels": [
        {"pdf": [1, 2], "style": "none"},
        {"pdf": [3, 20], "style": "arabic", "start": 1, "prefix": "1-"},
        {"pdf": [21, 22], "style": "roman", "start": 1, "prefix": "2-"},
        {"pdf": [23, 40], "style": "arabic", "start": 1, "prefix": "2-"},
    ]}
    assert labels.pdf_to_printed(index, 3) == "1-1"
    assert labels.printed_to_pdf(index, "1-5") == 7
    assert labels.printed_to_pdf(index, "2-5") == 27
    assert labels.printed_to_pdf(index, "2-ii") == 22
    for pdf in range(3, 41):
        assert labels.printed_to_pdf(index, labels.pdf_to_printed(index, pdf)) == pdf
    with pytest.raises(ValueError):
        labels.printed_to_pdf(index, 5)  # unprefixed label does not exist in this material
    assert labels.resolve_range(index, {"printed": ["2-1", "2-3"]}) == (23, 25)
    assert labels.resolve_range(index, {"pdf": [1, 2]}) == (1, 2)
    with pytest.raises(ValueError):
        labels.resolve_range(index, {"printed": ["2-3", "2-1"]})
    with pytest.raises(ValueError):
        labels.resolve_range(index, {"pdf": [39, 41]})
    assert not schemas.validate_state("index", {"v": 1, "id": "x", "pdf": "来源/x.pdf", "page_count": 40,
                                                "labels": index["labels"], "toc": [], "render": {}, "pages": {}})
