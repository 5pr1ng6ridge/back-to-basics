from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from PIL import Image, ImageDraw
from mcp.server.mcpserver.exceptions import ToolError

from study_harness import context, labels, pages, schemas, store


@pytest.fixture
def image_pdf(tmp_path):
    original = tmp_path / "original.pdf"
    images = []
    for color in ("black", "blue", "red"):
        image = Image.new("RGB", (300, 400), "white")
        ImageDraw.Draw(image).rectangle((30, 40, 270, 360), fill=color)
        images.append(image)
    images[0].save(original, save_all=True, append_images=images[1:])
    return original


def test_detect_labels_noisy_headers():
    texts = {p: f"正文中一个数 17\n普通正文\n更多正文\n{p - 20}  第 2 章线性方程组的求解"
             for p in range(22, 101) if p % 7}
    texts[49] = "开章无页眉\n正文"
    texts[65] = "OCR 噪声\n9999 第 2 章"
    detected = pages.detect_labels(texts, 105)
    index = {"labels": detected}
    assert detected == [{"pdf": [1, 20], "style": "none"},
                        {"pdf": [21, 105], "style": "arabic", "start": 1}]
    for pdf in range(21, 106):
        assert labels.printed_to_pdf(index, labels.pdf_to_printed(index, pdf)) == pdf


def test_detect_multiple_offsets_and_unlabelled():
    texts = {p: f"{p-5}\n正文\n正文" for p in range(6, 31)}
    texts.update({p: f"正文\n正文\n附录 {p+70}" for p in range(31, 51)})
    detected = pages.detect_labels(texts, 50)
    index = {"labels": detected}
    assert labels.printed_to_pdf(index, 1) == 6
    assert labels.printed_to_pdf(index, 101) == 31
    assert detected[-1]["style"] == "arabic"
    assert pages.detect_labels({1: "普通文字", 2: ""}, 2) == [{"pdf": [1, 2], "style": "none"}]


def test_ingest_copy_extract_and_preserve_pages(course, image_pdf):
    digest = store.sha256_file(image_pdf)
    result = pages.ingest(course, "scanned", image_pdf, title="扫描教材", short="Scan")
    index = course.index("scanned")
    assert result["page_count"] == 3
    assert result["toc_count"] == 0
    assert schemas.validate_state("index", index) == []
    assert index["render"] == {"long_edge": 1600, "gray": True, "crop": True}
    copied = course.study.root / index["pdf"]
    assert copied != image_pdf
    assert store.sha256_file(copied) == digest == store.sha256_file(image_pdf)
    assert store.read_text(course.ocr_dir("scanned") / "p0001.txt") == ""
    index["pages"] = {"1": {"t": "verified", "model": "vision"}}
    store.write_json(course.index_json("scanned"), index)
    mtime = copied.stat().st_mtime_ns
    pages.ingest(course, "scanned", image_pdf)
    assert copied.stat().st_mtime_ns == mtime
    assert course.index("scanned")["pages"] == index["pages"]
    assert course.material("scanned")["title"] == "扫描教材"
    assert len([m for m in course.meta()["materials"] if m["id"] == "scanned"]) == 1


def test_render_cache_grayscale_crop_threadsafe(course, image_pdf):
    pages.ingest(course, "scan", image_pdf)
    path = pages.render_page(course, "scan", 1)
    with Image.open(path) as image:
        assert image.mode == "L"
        assert max(image.size) < 1600  # White margins were cropped after scaling.
    stamp = path.stat().st_mtime_ns
    with ThreadPoolExecutor(max_workers=4) as executor:
        assert all(p == path for p in executor.map(lambda n: pages.render_page(course, "scan", n), [1] * 8))
    assert path.stat().st_mtime_ns == stamp
    index = course.index("scan")
    index["render"]["crop"] = False
    store.write_json(course.index_json("scan"), index)
    uncropped = pages.render_page(course, "scan", 2)
    with Image.open(uncropped) as image:
        assert max(image.size) == 1600
        assert image.mode == "L"


def test_page_tools_and_labels(course, image_pdf):
    context.get_study().set_active("demo")
    pages.ingest(course, "scan", image_pdf)
    result = pages.source_set_labels("scan", [{"pdf": [1, 3], "style": "arabic", "start": 5}])
    assert result["samples"][0] == {"pdf": 1, "printed": "5"}
    assert pages.page_resolve("scan", printed=6) == {
        "pdf": 2, "printed": "6", "section": None, "label": "scan p.6", "transcribed": False}
    output = pages.page_image("scan", printed=5, count=2)
    import json
    content = json.loads(output[0])
    assert [p["pdf"] for p in content["pages"]] == [1, 2]
    assert all(Path(p["path"]).is_absolute() and "\\" not in p["path"] for p in content["pages"])
    assert len(pages.page_image("scan", pdf=1, inline=True)) == 2
    for kwargs in ({"pdf": 1, "count": 9}, {"pdf": 3, "count": 2}, {"pdf": 0}, {"printed": 5, "pdf": 1}, {}):
        with pytest.raises(ToolError):
            pages.page_image("scan", **kwargs)
    before = store.read_text(course.index_json("scan"))
    with pytest.raises(ToolError):
        pages.source_set_labels("scan", [{"pdf": [1, 1], "style": "none"}])
    assert store.read_text(course.index_json("scan")) == before
    with pytest.raises(ToolError):
        pages.source_set_labels("scan", [{"pdf": [1, 2], "style": "arabic", "start": 1},
                                         {"pdf": [3, 3], "style": "arabic", "start": 1}])


def test_source_toc(course):
    result = pages.source_toc("demo-book", max_level=1)
    assert result["page_count"] == 120
    assert len(result["toc"]) == 2
    assert result["toc"][0]["printed"] == "1"
    assert set(result["toc"][0]) == {"title", "level", "section", "pdf", "printed"}


def test_shared_library_reingest_attach_list_and_conflict(course, image_pdf, monkeypatch):
    from study_harness import course as courses

    pages.ingest(course, 'shared', image_pdf, title='共享教材', short='Share')
    assert course.material_dir('shared') == course.study.library_dir / 'shared'
    pages.source_set_labels('shared', [{'pdf': [1, 3], 'style': 'arabic', 'start': 1}])
    store.atomic_write_text(course.text_dir('shared') / 'p0001.md', '人工转录')
    store.atomic_write_text(course.ocr_dir('shared') / 'p0001.txt', '保留 OCR')
    store.atomic_write_text(course.study.map_yaml('shared'), 'sections: []\n')
    courses.course_create('second', '第二门')
    second = context.get_course()
    assert not second.attached('shared')
    assert pages.page_resolve('shared', printed=1)['transcribed']
    assert pages.source_toc('shared')['page_count'] == 3
    assert pages.render_page(second, 'shared', 1).is_file()
    monkeypatch.setattr(pages.pdfium, 'PdfDocument', lambda *a, **k: pytest.fail('must reuse extraction'))
    pages.ingest(second, 'shared', image_pdf, title='新共享标题')
    assert second.attached('shared') and course.attached('shared')
    assert course.material('shared')['title'] == '新共享标题'
    assert store.read_text(second.ocr_dir('shared') / 'p0001.txt') == '保留 OCR'
    assert second.index('shared')['labels'][0]['style'] == 'arabic'
    pages.source_attach('shared')
    assert len(second.meta()['materials']) == 1
    summary = next(m for m in pages.source_list()['materials'] if m['id'] == 'shared')
    assert summary == {'id': 'shared', 'title': '新共享标题', 'short': 'Share', 'page_count': 3,
                       'transcribed': 1, 'courses': ['demo', 'second'], 'has_map': True}
    changed_pdf = image_pdf.with_name('changed.pdf')
    changed_pdf.write_bytes(image_pdf.read_bytes() + b'\n% changed\n')
    before = store.read_text(second.index_json('shared'))
    with pytest.raises(ToolError, match='不同 sid'):
        pages.ingest(second, 'shared', changed_pdf)
    assert store.read_text(second.index_json('shared')) == before
    with pytest.raises(ToolError):
        pages.source_attach('missing')


def test_prefixed_labels_and_scan_warning(course, image_pdf):
    result = pages.ingest(course, 'volumes', image_pdf)
    assert any('目录' in w and 'page_image' in w for w in result['warnings'])
    ranges = [{'pdf': [1, 1], 'style': 'arabic', 'start': 1, 'prefix': '1-'},
              {'pdf': [2, 3], 'style': 'arabic', 'start': 1, 'prefix': '2-'}]
    pages.source_set_labels('volumes', ranges)
    assert pages.page_resolve('volumes', printed='2-1')['pdf'] == 2
    assert pages.page_resolve('volumes', pdf=3)['printed'] == '2-2'
    ranges[1]['prefix'] = '1-'
    with pytest.raises(ToolError, match='重复'):
        pages.source_set_labels('volumes', ranges)


def test_real_book_ingest_and_render(course, strang_pdf):
    result = pages.ingest(course, "strang", strang_pdf)
    index = course.index("strang")
    assert result["page_count"] == 634
    assert result["toc_count"] > 0
    assert result["evidence"]
    for printed, pdf in [(78, 98), (280, 300), (5, 25), (380, 400)]:
        assert labels.printed_to_pdf(index, printed) == pdf
    # Disable crop to verify the configured render scale exactly.
    index["render"]["crop"] = False
    store.write_json(course.index_json("strang"), index)
    path = pages.render_page(course, "strang", 98)
    with Image.open(path) as image:
        assert max(image.size) == 1600
        assert image.mode == "L"
