import sys
import types

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from study_harness import schemas, store, transcripts


@pytest.fixture
def fake_lint(monkeypatch):
    module = types.ModuleType("study_harness.lint")
    module.lint_markdown = lambda *args, **kwargs: {"errors": [], "warnings": []}
    monkeypatch.setitem(sys.modules, "study_harness.lint", module)
    import study_harness
    monkeypatch.setattr(study_harness, "lint", module, raising=False)
    return module


def test_transcript_save_frontmatter_index(course, fake_lint):
    result = transcripts.transcript_save("demo-book", 98, "## 正文\n\n$x^2$\n", "vision-test")
    assert result["ok"] and not result["errors"]
    text = transcripts.get_transcript(course, "demo-book", 98)
    frontmatter = store.loads_yaml(text.split("---")[1])
    assert frontmatter == {"pdf": 98, "printed": "78", "section": "2.3", "model": "vision-test",
                          "at": "2026-10-21T10:00:00+08:00", "status": "draft"}
    assert text.endswith("$x^2$\n")
    index = course.index("demo-book")
    assert index["pages"]["98"] == {"t": "draft", "model": "vision-test", "at": frontmatter["at"]}
    assert schemas.validate_state("index", index) == []
    assert transcripts.transcript_status("demo-book", 77, 79) == {"total": 3, "done": [78], "missing": [77, 79]}
    assert transcripts.get_transcript(course, "demo-book", 99) is None
    assert transcripts.ocr_text(course, "demo-book", 99) is None


def test_lint_errors_do_not_write(course, fake_lint):
    fake_lint.lint_markdown = lambda *args, **kwargs: {"errors": ["公式错误"], "warnings": ["提醒"]}
    before = store.read_text(course.index_json("demo-book"))
    result = transcripts.transcript_save("demo-book", 98, "bad", "vision-test")
    assert result == {"ok": False, "path": None, "errors": ["公式错误"], "warnings": ["提醒"]}
    assert transcripts.get_transcript(course, "demo-book", 98) is None
    assert store.read_text(course.index_json("demo-book")) == before


def test_page_text_layers_and_limits(course, fake_lint):
    store.atomic_write_text(course.ocr_dir("demo-book") / "p0098.txt", "OCR 公式不可靠")
    transcripts.transcript_save("demo-book", 98, "视觉转录", "vision")
    best = transcripts.page_text("demo-book", printed=78)["pages"][0]
    assert best["layer"] == "transcript" and "视觉转录" in best["text"]
    ocr = transcripts.page_text("demo-book", pdf=98, layer="ocr")["pages"][0]
    assert ocr["layer"] == "ocr" and "公式" in ocr["note"]
    assert transcripts.page_text("demo-book", pdf=99)["pages"][0]["text"] is None
    for kwargs in ({"count": 11}, {"count": 0}, {"layer": "unknown"}):
        with pytest.raises(ToolError):
            transcripts.page_text("demo-book", pdf=98, **kwargs)
    with pytest.raises(ToolError):
        transcripts.transcript_status("demo-book", 78, 999)


def test_unattached_library_transcripts_and_search_scopes(course, fake_lint):
    from study_harness import context, course as courses

    store.atomic_write_text(course.ocr_dir('demo-book') / 'p0098.txt', '共享材料的文字')
    courses.course_create('other', '另一门课')
    assert not context.get_course().attached('demo-book')
    assert transcripts.page_text('demo-book', pdf=98)['pages'][0]['text'] == '共享材料的文字'
    assert transcripts.transcript_save('demo-book', 98, '共享材料的视觉转录', 'vision')['ok']
    assert transcripts.transcript_status('demo-book', 78, 78)['done'] == [78]
    assert transcripts.text_search('共享材料')['results'] == []
    assert transcripts.text_search('共享材料', scope='all')['results'][0]['sid'] == 'demo-book'
    assert transcripts.text_search('共享材料', sid='demo-book')['results'][0]['layer'] == 'transcript'
    with pytest.raises(ToolError, match='scope'):
        transcripts.text_search('共享材料', scope='unknown')


def test_transcript_status_prefixed_labels(course, fake_lint):
    index = course.index('demo-book')
    index['labels'] = [{'pdf': [1, 60], 'style': 'arabic', 'start': 1, 'prefix': '1-'},
                       {'pdf': [61, 120], 'style': 'arabic', 'start': 1, 'prefix': '2-'}]
    store.write_json(course.index_json('demo-book'), index)
    assert transcripts.transcript_save('demo-book', 61, '第二卷', 'vision')['ok']
    assert transcripts.transcript_status('demo-book', '2-1', '2-3') == {
        'total': 3, 'done': ['2-1'], 'missing': ['2-2', '2-3']}


def test_search_whitespace_priority_and_regex(course, fake_lint):
    store.atomic_write_text(course.ocr_dir("demo-book") / "p0098.txt", "向 量 空 间 OCR")
    store.atomic_write_text(course.ocr_dir("demo-book") / "p0099.txt", "向 量\n空 间 第二页")
    transcripts.transcript_save("demo-book", 98, "向量空间的视觉转录", "vision")
    result = transcripts.text_search("向量空间")["results"]
    assert [(p["pdf"], p["layer"]) for p in result] == [(98, "transcript"), (99, "ocr")]
    assert result[0]["printed"] == "78"
    assert len(transcripts.text_search("向 量 空间", limit=1)["results"]) == 1
    assert transcripts.text_search("第二.", regex=True)["results"][0]["pdf"] == 99
    assert transcripts.text_search("不存在")["results"] == []
    for query in ("", "   "):
        with pytest.raises(ToolError):
            transcripts.text_search(query)
    with pytest.raises(ToolError):
        transcripts.text_search("[", regex=True)
