"""Tracks, parked fragments, and the upgrade from the retired workflow."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from starlette.testclient import TestClient

from study_harness import context, migrate, nodes, notes, pages, store, teaching, tracks, viewer_http
from study_harness import course as courses


def _outline(course):
    store.write_yaml(course.outline_yaml, {'v': 1, 'course': course.id,
                                          'units': [{'id': 'u1', 'title': '线性组合'}]})
    store.write_json(course.progress_json, {'v': 1, 'units': {}})


def _legacy_explore(vault):
    explore = context.Course(vault, 'explore')
    store.write_yaml(explore.course_yaml, {'v': 1, 'id': 'explore', 'title': '自由探索',
                                           'kind': 'explore', 'materials': []})
    store.write_json(explore.progress_json, {'v': 1, 'bookmark': None, 'units': {}})
    return explore


def test_create_track_and_resolve_fragment_origin(vault, monkeypatch):
    fragment = nodes.capture('投影有什么用？')
    path = vault.root / fragment['path']
    before = store.read_text(path)
    body = before.split('---\n', 2)[2].replace('\n', '\r\n')
    store.atomic_write_text(path, before.split('---\n', 2)[0] + '---\n' + before.split('---\n', 2)[1]
                            + 'branches: [older, projections, older]\n---\n' + body)
    assert notes._read_note(path)[0]['branches'] == ['older', 'projections', 'older']
    before_fields = dict(notes._read_note(path)[0])
    result = tracks.track_create('projections', '投影', '理解最小二乘', [
        '几何直觉', {'title': '正交投影', 'objectives': ['推导公式'], 'concepts': ['orthogonality'],
                     'question': '误差与哪个空间正交？'},
    ], origin={'fragment': fragment['id'], 'quote': '投影'})
    selected = vault.course('projections')
    assert result == {'course': 'projections', 'title': '投影', 'units': courses.get_units(selected),
                      'url': viewer_http.viewer_url(selected)}
    assert vault.last_id() == vault.active_id() == 'projections'
    assert selected.is_track and selected.meta()['materials'] == []
    assert selected.meta()['created'] == '2026-10-21'
    assert selected.outline()['units'] == [
        {'id': 's1', 'title': '几何直觉', 'chapter': '投影'},
        {'id': 's2', 'title': '正交投影', 'chapter': '投影', 'objectives': ['推导公式'],
         'concepts': ['orthogonality'], 'question': '误差与哪个空间正交？'},
    ]
    assert selected.progress() == {'v': 1, 'bookmark': None,
                                   'units': {'s1': {'state': 'ready'}, 's2': {'state': 'ready'}}}
    assert notes._CACHE[path][1] == {**before_fields, 'branches': ['older', 'projections']}
    assert '起点 [[投影有什么用？]]' in store.read_text(vault.root / '00-home.md')
    assert store.read_text(path).split('---\n', 2)[2] == body
    saved = path.read_bytes()
    with pytest.raises(ToolError, match='已存在'):
        tracks.track_create('projections', '重复', '目标', ['站'], origin={'fragment': fragment['id']})
    assert path.read_bytes() == saved

    monkeypatch.setattr(viewer_http, 'ensure_viewer', lambda c: viewer_http.viewer_url(c))
    result = courses.course_get()
    assert result['kind'] == 'track' and result['invalid'] == [] and result['goal'] == '理解最小二乘'
    assert result['status'] == 'active'
    assert result['origin'] == {'type': 'fragment', 'id': fragment['id'], 'title': '投影有什么用？', 'quote': '投影'}
    assert courses.progress_update('s1', step='track')['bookmark']['step'] == 'track'
    note = notes.note_upsert(
        'concept', 'projection', '投影笔记',
        fields={'source_fragment': fragment['id'], 'domain': '理学/数学'},
    )
    assert notes._read_note(vault.root / note['path'])[0]['courses'] == ['projections']


def test_unit_origin_without_origin_and_viewer_failure(course, monkeypatch):
    _outline(course)

    def unavailable(_):
        raise OSError('viewer unavailable')

    monkeypatch.setattr(viewer_http, 'viewer_url', unavailable)
    own = tracks.track_create('offshoot', '延伸', '探索例子', ['第一站'], origin={'course': 'demo', 'unit': 'u1'})
    assert own['url'] is None
    tracks.track_create('nested', '延伸的延伸', '探索反例', ['第二站'], origin={'course': 'offshoot', 'unit': 's1'})
    tracks.track_create('independent', '独立', '探索定义', ['定义'])
    rows = {row['id']: row for row in courses.course_summaries(course.study)}
    assert rows['offshoot']['origin'] == {'type': 'unit', 'course': 'demo', 'unit': 'u1',
                                         'title': '线性组合', 'course_title': '演示课程'}
    assert rows['nested']['origin']['title'] == '第一站'
    assert rows['independent']['origin'] is None
    course.outline_yaml.unlink()
    course.course_yaml.unlink()
    row = next(row for row in courses.course_summaries(course.study) if row['id'] == 'offshoot')
    assert row['origin'] == {**rows['offshoot']['origin'], 'title': None, 'course_title': None}


@pytest.mark.parametrize('patch', [
    {'id': '../bad'}, {'id': 'library'}, {'id': 'explore'}, {'id': 'demo'}, {'title': ' '}, {'goal': ''},
    {'stations': []}, {'stations': ['站'] * 9}, {'stations': [' ']}, {'stations': [{'title': '站', 'pages': []}]},
    {'stations': [{'title': '站', 'concepts': 'bad'}]}, {'stations': [{'title': '站', 'question': 1}]},
    {'origin': {'fragment': 'missing'}}, {'origin': {'course': 'demo'}}, {'origin': {'course': 'demo', 'unit': 'none'}},
    {'origin': {'fragment': 'F', 'course': 'demo', 'unit': 'u1'}}, {'origin': {'fragment': 'F', 'quote': '字' * 501}},
])
def test_invalid_create_writes_nothing(course, patch: dict):
    _outline(course)
    vault = course.study
    seed = nodes.capture('候选起点')
    before = {p: p.read_bytes() for p in vault.root.rglob('*') if p.is_file()}
    params: dict = {'id': 'track-id', 'title': '支线', 'goal': '目标', 'stations': ['站']}
    if 'origin' in patch and patch['origin'].get('fragment') == 'F':
        patch = {'origin': {**patch['origin'], 'fragment': seed['id']}}
    with pytest.raises(ToolError):
        tracks.track_create(**(params | patch))
    assert {p: p.read_bytes() for p in vault.root.rglob('*') if p.is_file()} == before


def test_update_and_promote(vault):
    with pytest.raises(ToolError, match='不是支线'):
        tracks.track_update(track='demo', add=['站'])
    tracks.track_create('sidebar', '数值方法', '理解消元', ['消元'], origin={'fragment': nodes.capture('误差')['id']})
    selected = vault.course('sidebar')
    before = selected.meta()
    with pytest.raises(ToolError, match='source_attach'):
        tracks.track_update(promote=True, add=['主元'])
    assert selected.meta() == before and len(selected.outline()['units']) == 1
    courses.progress_update('s1', state='done', step='track')
    result = tracks.track_update(add=['主元', {'title': '稳定性'}], status='paused', goal='分析误差', title='数值线性代数')
    assert result['status'] == 'paused' and result['goal'] == '分析误差'
    assert [unit['id'] for unit in result['units']] == ['s1', 's2', 's3']
    assert [unit['state'] for unit in result['units']] == ['done', 'ready', 'ready']
    assert {unit['chapter'] for unit in result['units']} == {'数值线性代数'}
    assert selected.progress()['bookmark']['step'] == 'track'
    invalid_updates: list[dict] = [
        {'status': 'unknown', 'add': ['站']}, {'goal': '', 'title': '不保存'}, {'add': ['站'] * 38},
    ]
    for kwargs in invalid_updates:
        with pytest.raises(ToolError):
            tracks.track_update(**kwargs)
    assert selected.meta()['title'] == '数值线性代数'
    assert len(selected.outline()['units']) == 3
    assert tracks.track_update(add=['练习' for _ in range(37)])['units'][-1]['id'] == 's40'
    pages.source_attach('demo-book')
    result = tracks.track_update(promote=True)
    assert result['kind'] == 'course' and len(result['units']) == 40
    assert not selected.is_track and selected.meta()['promoted'] == '2026-10-21'
    assert selected.meta()['goal'] == '分析误差' and selected.meta()['origin'] == before['origin']


def test_track_writes_can_retry_after_metadata_write_fails(vault, monkeypatch):
    seed = nodes.capture('起点')
    path = vault.root / seed['path']
    original = path.read_bytes()
    selected = context.Course(vault, 'branch')
    write = store.atomic_write_text

    def fail_course_yaml(path, content):
        if path == selected.course_yaml:
            raise OSError('test metadata write failure')
        write(path, content)

    with monkeypatch.context() as fails:
        fails.setattr(store, 'atomic_write_text', fail_course_yaml)
        with pytest.raises(OSError, match='test metadata write failure'):
            tracks.track_create('branch', '支线', '目标', ['原站'], origin={'fragment': seed['id']})
    assert path.read_bytes() == original
    assert all(not state.exists() for state in (selected.course_yaml, selected.outline_yaml, selected.progress_json))

    tracks.track_create('branch', '支线', '目标', ['原站'], origin={'fragment': seed['id']})
    files = (selected.course_yaml, selected.outline_yaml, selected.progress_json)
    snapshot = [state.read_bytes() for state in files]
    with monkeypatch.context() as fails:
        fails.setattr(store, 'atomic_write_text', fail_course_yaml)
        with pytest.raises(OSError, match='test metadata write failure'):
            tracks.track_update(add=['新站'], title='新标题')
    assert [state.read_bytes() for state in files] == snapshot
    assert [unit['id'] for unit in tracks.track_update(add=['新站'], title='新标题')['units']] == ['s1', 's2']


def test_concurrent_tracks_preserve_backlink_and_append_order(vault):
    seed = nodes.capture('并发起点')

    def create(id):
        return tracks.track_create(id, id, '目标', ['初始'], origin={'fragment': seed['id']})

    def append(station):
        return tracks.track_update(track='branch-a', add=[station])

    with ThreadPoolExecutor(max_workers=2) as workers:
        assert {row['course'] for row in workers.map(create, ['branch-a', 'branch-b'])} == {'branch-a', 'branch-b'}
        list(workers.map(append, ['站 A', '站 B']))
    assert sorted(notes._read_note(vault.root / seed['path'])[0]['branches']) == ['branch-a', 'branch-b']
    units = vault.course('branch-a').outline()['units']
    assert [unit['id'] for unit in units] == ['s1', 's2', 's3']
    assert {unit['title'] for unit in units[1:]} == {'站 A', '站 B'}


def test_capture_sources_and_http_track_contract(course):
    _outline(course)
    vault = course.study
    seed = nodes.capture('子空间为何需要一组基？', unit='u1')
    explicit = nodes.capture('教材里的疑问', course='demo')
    plain = nodes.capture('另一个问题')
    assert notes._read_note(vault.root / seed['path'])[0]['from'] == {'course': 'demo', 'unit': 'u1'}
    assert notes._read_note(vault.root / explicit['path'])[0]['from'] == {'course': 'demo'}
    assert 'from' not in notes._read_note(vault.root / plain['path'])[0]
    for kwargs in ({'course': 'missing'}, {'course': 'demo', 'unit': 'missing'}):
        with pytest.raises(ToolError):
            nodes.capture('不保存', **kwargs)
    tracks.track_create('basis', '空间的基', '区分张成与独立', ['张成', '独立', '维数'],
                        origin={'fragment': seed['id'], 'quote': '一组基'})
    courses.progress_update('s1', state='done')
    tracks.track_update(status='paused')
    # HTTP reads branches from course metadata, even when the frontmatter list is stale.
    path = vault.root / seed['path']
    text = store.read_text(path)
    fields, _, _ = notes._parse(text)
    fields['branches'] = ['stale']
    store.atomic_write_text(path, notes._replace_frontmatter(text, fields))
    with TestClient(viewer_http.create_app(vault)) as client:
        listing = client.get('/api/courses').json()
        assert set(listing) == {'last', 'due', 'courses'}
        row = next(row for row in listing['courses'] if row['id'] == 'basis')
        origin = {'type': 'fragment', 'id': seed['id'], 'title': '子空间为何需要一组基？', 'quote': '一组基'}
        assert row == {'id': 'basis', 'title': '空间的基', 'kind': 'track', 'units_total': 3, 'units_done': 1,
                       'bookmark': None, 'next_ready': {'id': 's2', 'title': '独立'}, 'pending': 0,
                       'goal': '区分张成与独立', 'status': 'paused', 'origin': origin, 'created': '2026-10-21'}
        assert client.get('/c/basis/api/course').json()['course'] == {
            'id': 'basis', 'title': '空间的基', 'kind': 'track', 'rigor': 'undergrad', 'materials': [],
            'goal': '区分张成与独立', 'status': 'paused', 'origin': origin,
            'teaching': {'mode': 'interactive', 'modes': teaching.mode_summaries(teaching.modes(vault.root))}, 'math_keys': None}
        fragment = client.get('/api/node/' + seed['id']).json()
        assert fragment['from'] == {'course': 'demo', 'unit': 'u1', 'course_title': '演示课程', 'title': '线性组合'}
        assert fragment['branches'] == [{'id': 'basis', 'title': '空间的基', 'status': 'paused',
                                         'units_done': 1, 'units_total': 3}]
        assert client.get('/api/node/' + explicit['id']).json()['from'] == {
            'course': 'demo', 'unit': None, 'course_title': '演示课程', 'title': None}
        assert client.get('/api/node/' + plain['id']).json()['from'] is None
        assert client.get('/api/node/' + plain['id']).json()['branches'] == []
    assert 'basis' in nodes.network(vault)['courses']


def test_empty_explore_cleanup_and_question_migration(course, monkeypatch):
    _outline(course)
    vault = course.study
    explore = _legacy_explore(vault)
    other = context.Course(vault, 'other')
    store.write_yaml(other.course_yaml, {**course.meta(), 'id': 'other'})
    for selected, at in [(course, '2026-10-20T09:00:00+08:00'), (other, '2026-10-20T02:00:00+00:00')]:
        store.write_json(selected.progress_json, {'v': 1, 'units': {}, 'bookmark': {'unit': 'u1', 'step': 'teach', 'at': at}})
    tracks.track_create('side', '支线', '目标', ['站'])
    courses.progress_update('s1', step='track')
    vault.set_active(explore.id)
    store.write_json(vault.state_json, {'last': explore.id, 'keep': True})
    parked = vault.study_dir / 'questions.jsonl'
    for i, (text, status, cid) in enumerate([('保留归属', 'open', 'demo'), ('探索问题', 'open', 'explore'),
                                            ('已结案', 'done', 'demo'), ('不再追究', 'dropped', 'demo')]):
        store.append_jsonl(parked, {'id': f'q{i}', 'text': text, 'status': status, 'course': cid, 'unit': 'u1'})
    original_questions = parked.read_bytes()
    note = vault.root / '10-概念与定理' / '笔记.md'
    body = b'\r\n# Notebook\r\n\r\n## Old text\r\n  spaces\r\n'
    store.atomic_write_bytes(note, b'---\r\nid: note\r\nkind: concept\r\ntitle: Note\r\ncourses: [explore, demo]\r\n---\r\n' + body)
    monkeypatch.setattr(viewer_http, 'ensure_viewer', lambda c: viewer_http.viewer_url(c))
    assert courses.course_get(course='demo')['upgrade_needed']
    result = migrate.vault_upgrade()
    backup = Path(result['backup'])
    assert result['explore'] == 'removed' and not explore.dir.exists()
    assert (backup / 'explore' / 'course.yaml').exists() and (backup / parked.name).read_bytes() == original_questions
    assert store.read_json(vault.state_json) == {'last': 'other', 'keep': True}
    assert result['notes_updated'] == [note.relative_to(vault.root).as_posix()]
    assert notes._read_note(note)[0]['courses'] == ['demo'] and note.read_bytes().endswith(body)
    assert result['fragments_from_questions'] == 2 and not parked.exists()
    assert parked.with_name('questions.migrated.jsonl').read_bytes() == original_questions
    fragments = {node.title: node.fields for node in nodes._fragments(vault)}
    assert set(fragments) == {'保留归属', '探索问题'}
    assert fragments['保留归属']['from'] == {'course': 'demo', 'unit': 'u1'}
    assert 'from' not in fragments['探索问题']
    assert {row['source'] for row in fragments.values()} == {'chat'}
    assert not courses.course_get(course='demo')['upgrade_needed']
    assert migrate.vault_upgrade() == {'backup': None, 'moved': [], 'merged': [], 'conflicts': [],
                                       'port': result['port'], 'explore': None, 'fragments_from_questions': 0,
                                       'notes_updated': []}


@pytest.mark.parametrize('content', ['topic', 'lesson', 'attempt'])
def test_explore_with_learning_data_is_converted(vault, content):
    explore = _legacy_explore(vault)
    old_units = []
    if content == 'topic':
        old_units = [{'id': 't-20261021-1', 'title': '旧问题', 'chapter': '自由探索'}]
        store.write_yaml(explore.outline_yaml, {'v': 1, 'course': explore.id, 'units': old_units})
    elif content == 'lesson':
        store.atomic_write_text(explore.lesson_md('t-20261021-1'), '保留的讲义')
    else:
        store.append_jsonl(explore.attempts_jsonl, {'unit': 't-20261021-1', 'item': 'old'})
    vault.set_active(explore.id)
    store.append_jsonl(vault.study_dir / 'questions.jsonl', {'id': 'q1', 'text': '继续探索', 'status': 'open',
                                                           'course': 'explore', 'unit': 't-20261021-1'})
    assert migrate.vault_upgrade()['explore'] == 'converted'
    assert explore.is_track and explore.meta()['title'] == '自由探索（旧专题）'
    assert explore.meta()['goal'] == '旧的自由探索专题' and explore.meta()['status'] == 'active'
    outline = explore.outline()
    assert outline is not None and outline['units'] == old_units and vault.last_id() == 'explore'
    assert nodes._fragments(vault)[0].fields['from'] == {'course': 'explore', 'unit': 't-20261021-1'}
    assert migrate.vault_upgrade()['backup'] is None


def test_removed_explore_clears_last_with_no_bookmark(vault):
    explore = _legacy_explore(vault)
    vault.set_active(explore.id)
    assert migrate.vault_upgrade()['explore'] == 'removed'
    assert 'last' not in store.read_json(vault.state_json)
    assert vault.last_id() == 'demo'
