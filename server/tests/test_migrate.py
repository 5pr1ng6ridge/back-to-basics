from pathlib import Path
import shutil

import pytest
from PIL import Image

from study_harness import context, course as courses, lint, migrate, pages, store, transcripts


@pytest.fixture
def legacy(course):
    study = course.study
    library = study.library_dir / 'demo-book'
    old = course.dir / 'materials' / 'demo-book'
    old.parent.mkdir(parents=True)
    shutil.move(str(library), old)
    study.library_dir.rmdir()
    index = store.read_json(old / 'index.json')
    index.pop('title', None)
    index.pop('short', None)
    # A real, tiny PDF allows page tools to render after upgrade.
    pdf = study.root / index['pdf']
    Image.new('RGB', (100, 150), 'white').save(pdf)
    index.update(page_count=1, labels=[{'pdf': [1, 1], 'style': 'arabic', 'start': 1}], toc=[],
                 sha256=store.sha256_file(pdf), pages={'1': {'t': 'draft', 'model': 'vision'}})
    store.write_json(old / 'index.json', index)
    store.atomic_write_text(old / 'text' / 'p0001.md', '保留的视觉转录\n')
    store.atomic_write_text(old / 'ocr' / 'p0001.txt', '保留的 OCR\n')
    store.atomic_write_bytes(old / 'cache' / 'p0001.png', b'legacy cache')
    store.atomic_write_text(old / 'map.yaml', 'v: 1\nsid: demo-book\nsections: []\n')
    store.write_json(study.state_json, {'active': course.id, 'other': 'preserve'})
    store.write_json(course.progress_json, {'v': 1, 'units': {}})
    store.atomic_write_text(course.lesson_md('u1'), '旧课件')
    store.atomic_write_text(study.root / '00-home.md', '用户首页\n')
    store.atomic_write_text(study.root / '10-概念与定理' / '笔记.md', '用户笔记\n')
    return course, old


def test_upgrade_preserves_layout_data_port_and_is_idempotent(legacy, monkeypatch):
    course, old = legacy
    study = course.study
    assert study.layout() == 1
    assert 'viewer' not in course.meta()
    original_config = study.vault_config()
    outside = {p.relative_to(study.root): p.read_bytes() for p in study.root.rglob('*')
               if p.is_file() and not p.is_relative_to(study.study_dir)}
    result = migrate.vault_upgrade()
    backup = Path(result['backup'])
    assert backup.parent == study.root / '.study-backup'
    assert (backup / 'demo/materials/demo-book/text/p0001.md').read_bytes() == '保留的视觉转录\n'.encode()
    assert (backup / 'demo/materials/demo-book/ocr/p0001.txt').is_file()
    assert not list(backup.rglob('cache'))
    assert store.read_json(backup / 'state.json')['active'] == 'demo'
    assert result == {'backup': result['backup'], 'moved': ['demo-book'], 'merged': [], 'conflicts': [],
                      'port': context.default_port('demo'), 'explore': None,
                      'fragments_from_questions': 0, 'notes_updated': []}
    assert study.layout() == 2 and not old.exists()
    target = study.library_dir / 'demo-book'
    assert course.material_dir('demo-book') == target
    assert (target / 'cache/p0001.png').read_bytes() == b'legacy cache'
    assert transcripts.get_transcript(course, 'demo-book', 1) == '保留的视觉转录\n'
    assert transcripts.ocr_text(course, 'demo-book', 1) == '保留的 OCR\n'
    assert course.index('demo-book')['title'] == '演示教材'
    assert course.index('demo-book')['short'] == 'Demo'
    assert course.index('demo-book')['pages']['1']['model'] == 'vision'
    assert study.vault_config() == {**original_config, 'viewer': {'port': context.default_port('demo')}}
    assert store.read_json(study.state_json) == {'last': 'demo', 'other': 'preserve'}
    assert study.course_ids() == ['demo']
    home = study.root / '00-home.md'
    original_home = outside.pop(home.relative_to(study.root))
    assert home.read_bytes().startswith(original_home + b'\n\n<!-- study:home:start -->\n')
    assert '<!-- study:home:end -->' in store.read_text(home)
    for relative, data in outside.items():
        assert (study.root / relative).read_bytes() == data
    before = {p.relative_to(study.root): (p.read_bytes(), p.stat().st_mtime_ns)
              for p in study.root.rglob('*') if p.is_file()}
    second = migrate.vault_upgrade()
    assert second == {'backup': None, 'moved': [], 'merged': [], 'conflicts': [],
                      'port': result['port'], 'explore': None,
                      'fragments_from_questions': 0, 'notes_updated': []}
    after = {p.relative_to(study.root): (p.read_bytes(), p.stat().st_mtime_ns)
             for p in study.root.rglob('*') if p.is_file()}
    assert after == before
    assert len(list(backup.parent.iterdir())) == 1
    # Tools continue to read the migrated material, including from another course.
    courses.course_create('second', '第二门')
    assert pages.page_resolve('demo-book', printed=1)['transcribed']
    assert '视觉转录' in transcripts.page_text('demo-book', pdf=1)['pages'][0]['text']
    assert transcripts.text_search('视觉转录', scope='all')['results'][0]['sid'] == 'demo-book'
    assert pages.source_attach('demo-book')['course'] == 'second'
    assert pages.source_list()['materials'][0]['courses'] == ['demo', 'second']
    assert lint.lint_markdown(context.get_course(), '[引用](cite:demo-book/1)')['errors'] == []
    # Remove the fake legacy cache to exercise real rendering against the preserved PDF.
    (target / 'cache/p0001.png').unlink()
    assert pages.render_page(context.get_course(), 'demo-book', 1).is_file()
    from study_harness import viewer_http
    monkeypatch.setattr(viewer_http, 'ensure_viewer', lambda c: viewer_http.viewer_url(c))
    assert not courses.course_get()['upgrade_needed']


def test_upgrade_merges_missing_files_and_keeps_conflicts(legacy):
    course, old = legacy
    study = course.study
    target = study.library_dir / 'demo-book'
    index = store.read_json(old / 'index.json')
    index.update(title='库中标题', pages={'2': {'t': 'verified'}})
    store.write_json(target / 'index.json', index)
    store.atomic_write_text(target / 'text/p0001.md', '库中现有正文')
    result = migrate.upgrade_vault(study)
    assert result['merged'] == ['demo-book'] and not result['conflicts']
    assert not old.exists()
    assert store.read_text(target / 'text/p0001.md') == '库中现有正文'
    assert store.read_text(target / 'ocr/p0001.txt') == '保留的 OCR\n'
    assert course.index('demo-book')['title'] == '库中标题'
    assert set(course.index('demo-book')['pages']) == {'1', '2'}
    # A different source hash must never remove or overwrite either directory.
    store.write_json(old / 'index.json', {**index, 'sha256': 'different'})
    store.atomic_write_text(old / 'text/p0001.md', '冲突正文')
    before = store.read_text(target / 'index.json')
    result = migrate.upgrade_vault(study)
    assert result['conflicts'][0]['sid'] == 'demo-book'
    assert result['moved'] == result['merged'] == []
    assert store.read_text(target / 'index.json') == before
    assert store.read_text(old / 'text/p0001.md') == '冲突正文'
    assert study.layout() == 1


def test_upgrade_selects_last_old_port_and_retains_vault_settings(legacy):
    course, _ = legacy
    study = course.study
    courses.course_create('other', '另一门课')
    other = study.course('other')
    meta = other.meta()
    meta['viewer'] = {'port': 5678}
    store.write_yaml(other.course_yaml, meta)
    config = study.vault_config()
    config['custom'] = {'untouched': ['a', 'b']}
    store.write_yaml(study.vault_yaml, config)
    assert migrate.upgrade_vault(study)['port'] == 5678
    assert study.viewer_port() == 5678
    assert study.vault_config()['custom'] == {'untouched': ['a', 'b']}
    config = study.vault_config()
    config['viewer']['port'] = 6789
    store.write_yaml(study.vault_yaml, config)
    assert migrate.upgrade_vault(study)['port'] == 6789
