import pytest
from mcp.server.mcpserver.exceptions import ToolError
from starlette.testclient import TestClient

from study_harness import attempts, lessons, lint, store, viewer_http


def widget(wid='q1', kind='numeric'):
    return '```widget:quiz\n' + store.dumps_json({'v': 1, 'id': wid, 'prompt': '求数值', 'kind': kind}) + '```'


@pytest.fixture
def prepared(course, monkeypatch):
    store.write_yaml(course.outline_yaml, {'v': 1, 'course': course.id, 'units': [
        {'id': 'u1', 'title': '消元', 'pages': {'sid': 'demo-book', 'printed': [78, 80]}},
    ]})
    monkeypatch.setattr(viewer_http, 'ensure_viewer', lambda c: viewer_http.viewer_url(c))
    return course


def test_replace_append_and_merge(prepared):
    result = lessons.lesson_save('u1', widget(), {'q1': {'kind': 'numeric', 'expected': '2'}})
    assert result['ok'] and result['url'].endswith('/#/lesson/u1')
    assert result['chars'] == len(widget())
    result = lessons.lesson_save('u1', widget('q2'), {'items': {'q2': {'kind': 'numeric', 'expected': '3'}}}, mode='append')
    assert result['ok']
    saved = lessons.lesson_get('u1')
    assert saved['md'] == widget() + '\n\n' + widget('q2')
    assert saved['sections'] == []
    assert set(saved['keys']['items']) == {'q1', 'q2'}
    assert saved['mtime'] > 0
    result = lessons.lesson_save('u1', '替换后的正文')
    assert result['ok'] and len(result['warnings']) == 2
    assert store.read_text(prepared.lesson_md('u1')) == '替换后的正文'


def test_replace_middle_section_renames_and_preserves_neighbors(prepared):
    first = '# 消元\n\n## 1 热身  \n\n第一步  '
    middle = '## 2 直觉\n\n### 从例子出发\n\n```markdown\n# 示例\n## 3 小结\n```\n\n旧正文'
    last = '## 3 小结\n\n第三步\n'
    original = first + '\n \t\n\n' + middle + '\n\n' + last
    assert lessons.lesson_save('u1', original)['ok']
    assert lessons.lesson_get('u1')['sections'] == ['1 热身', '2 直觉', '3 小结']

    replacement = '## 2 消元的直觉\n\n新正文  '
    result = lessons.lesson_save('u1', replacement + '\n\n \n', mode='section', section='  ## 2 直觉  ')
    assert result['ok']
    saved = lessons.lesson_get('u1')
    assert saved['md'] == '\n\n'.join((first, replacement, last))
    assert result['chars'] == len(saved['md'])
    assert saved['sections'] == ['1 热身', '2 消元的直觉', '3 小结']


def test_replace_last_section(prepared):
    original = '# 消元\n\n## 1 热身\n\n## 2 直觉\n\n旧正文'
    assert lessons.lesson_save('u1', original)['ok']
    replacement = '## 2 直觉\n\n新正文\n'
    assert lessons.lesson_save('u1', replacement, mode='section', section='2 直觉')['ok']
    assert lessons.lesson_get('u1')['md'] == '# 消元\n\n## 1 热身\n\n' + replacement


def test_section_inserts_next_section_and_merges_keys(prepared):
    first = '# 消元\n\n## 1 热身\n\n' + widget('q1')
    last = '# 附录\n\n## 3 小结\n\n总结'
    first_key = {'kind': 'numeric', 'expected': '2'}
    new_key = {'kind': 'numeric', 'expected': '3'}
    assert lessons.lesson_save('u1', first + '\n\n' + last, {'q1': first_key})['ok']
    replacement = '## 1 热身\n\n' + widget('q1') + '\n\n## 2 自测\n\n' + widget('q2')
    result = lessons.lesson_save('u1', replacement, {'q2': new_key}, mode='section', section='1 热身')
    assert result['ok'] and result['warnings'] == []
    saved = lessons.lesson_get('u1')
    assert saved['md'] == '\n\n'.join(('# 消元', replacement, last))
    assert saved['sections'] == ['1 热身', '2 自测', '3 小结']
    assert saved['keys']['items'] == {'q1': first_key, 'q2': new_key}


def test_section_requires_existing_lesson(prepared):
    with pytest.raises(ToolError, match='还没有课件'):
        lessons.lesson_save('u1', '## 热身', mode='section', section='热身')
    assert not prepared.lesson_md('u1').exists()
    assert not prepared.lesson_keys('u1').exists()


@pytest.mark.parametrize('section, markdown, message', [
    (None, '## 热身', 'section.*小节标题'),
    ('  ##  ', '## 热身', 'section.*小节标题'),
    ('不存在', '## 热身', '找不到小节.*热身.*直觉.*重复'),
    ('重复', '## 热身', '重复.*出现多次'),
    ('热身', '新正文', 'markdown 必须以 ##'),
    ('热身', '# 一级标题', 'markdown 必须以 ##'),
    ('热身', '### 三级标题', 'markdown 必须以 ##'),
    ('热身', '\n## 热身', 'markdown 必须以 ##'),
])
def test_section_errors_leave_lesson_unchanged(prepared, section, markdown, message):
    original = '# 消元\n\n## 热身\n\n## 直觉\n\n## 重复\n\n## 重复'
    assert lessons.lesson_save('u1', original)['ok']
    keys = store.read_text(prepared.lesson_keys('u1'))
    with pytest.raises(ToolError, match=message):
        lessons.lesson_save('u1', markdown, mode='section', section=section)
    assert store.read_text(prepared.lesson_md('u1')) == original
    assert store.read_text(prepared.lesson_keys('u1')) == keys


def test_section_lint_error_does_not_write_lesson_or_keys(prepared):
    original = '## 热身\n\n' + widget()
    assert lessons.lesson_save('u1', original, {'q1': {'kind': 'numeric', 'expected': '2'}})['ok']
    keys = store.read_text(prepared.lesson_keys('u1'))
    result = lessons.lesson_save('u1', '## 热身\n\n' r'正文\(x\)',
                                 {'q1': {'kind': 'numeric', 'expected': '3'}}, mode='section', section='热身')
    assert not result['ok'] and any('数学定界符' in error for error in result['errors'])
    assert store.read_text(prepared.lesson_md('u1')) == original
    assert store.read_text(prepared.lesson_keys('u1')) == keys


def test_lesson_saves_callout_with_math_and_widget(prepared):
    md = (
        '# 熵\n\n## 1 直觉\n\n'
        '> [!extend]- 拓展：熵 $H(p)$ 的名字\n'
        r'> 正文，含 $H(p)=-\sum p\log_2 p$。' '\n'
        '>\n'
        '> ```widget:quiz\n'
        '> {"v":1,"id":"x1","prompt":"怎么理解熵？","kind":"text"}\n'
        '> ```\n'
    )
    result = lessons.lesson_save('u1', md)
    assert result['ok'] and result['errors'] == []
    assert lint.extract_widgets(lessons.lesson_get('u1')['md']) == [
        ('quiz', {'v': 1, 'id': 'x1', 'prompt': '怎么理解熵？', 'kind': 'text'}, None, 8),
    ]


def test_no_writes_on_validation_failure(prepared):
    assert not lessons.lesson_save('u1', widget())['ok']
    assert not prepared.lesson_md('u1').exists()
    assert not prepared.lesson_keys('u1').exists()
    lessons.lesson_save('u1', '旧课件')
    md = store.read_text(prepared.lesson_md('u1'))
    keys = store.read_text(prepared.lesson_keys('u1'))
    for markdown, key in [(widget(), {'q1': {'kind': 'matrix', 'expected': []}}),
                          (widget(), {'q1': {'kind': 'numeric'}}),
                          ('正文\\(x\\)', None), (widget(), {'items': []})]:
        result = lessons.lesson_save('u1', markdown, key, mode='append')
        assert not result['ok']
        assert store.read_text(prepared.lesson_md('u1')) == md
        assert store.read_text(prepared.lesson_keys('u1')) == keys


def test_text_quiz_no_key_and_bad_unit(prepared):
    assert lessons.lesson_save('u1', widget(kind='text'))['ok']
    with pytest.raises(ToolError):
        lessons.lesson_save('u404', '正文')
    with pytest.raises(ToolError):
        lessons.lesson_get('u404')
    with pytest.raises(ToolError, match='replace.*append.*section'):
        lessons.lesson_save('u1', '正文', mode='other')


@pytest.mark.parametrize("prefix, continuation", [
    ("", ""),
    ("> > ", "> > "),
    ("- ", "  "),
    ("1. ", "   "),
    ("> - ", ">   "),
    ("- parent\n\n  - ", "    "),
])
def test_widget_validation_and_http_extraction_agree(prepared, monkeypatch, prefix, continuation):
    lines = widget().splitlines()
    md = prefix + lines[0] + "\n" + "\n".join(continuation + line for line in lines[1:])
    key = {'q1': {'kind': 'numeric', 'expected': '2'}}
    result = lessons.lesson_save('u1', md)
    assert not result['ok'] and any('缺少' in e for e in result['errors'])
    assert not prepared.lesson_md('u1').exists()
    assert not prepared.lesson_keys('u1').exists()
    assert lessons.lesson_save('u1', md, key)['ok']
    before_md = store.read_text(prepared.lesson_md('u1'))
    before_keys = store.read_text(prepared.lesson_keys('u1'))
    for invalid, error in [(md, '重复'), (md.replace('"v": 1', '"v": 2'), 'schema')]:
        result = lessons.lesson_save('u1', invalid, key, mode='append')
        assert not result['ok'] and any(error in e for e in result['errors'])
        assert store.read_text(prepared.lesson_md('u1')) == before_md
        assert store.read_text(prepared.lesson_keys('u1')) == before_keys

    # Exercise the real HTTP lookup while isolating grading/recording owned elsewhere.
    grades, records = [], []

    def grade(course, unit, item, kind, answer):
        grades.append((course, unit, item, kind, answer))
        return {'verdict': 'correct', 'checker': 'numeric', 'detail': None}

    monkeypatch.setattr(attempts, 'grade_with_keys', grade)
    monkeypatch.setattr(attempts, 'record', lambda course, **kwargs: records.append(kwargs))
    with TestClient(viewer_http.create_app(prepared)) as client:
        response = client.post('/c/demo/api/attempt', json={'unit': 'u1', 'item': 'q1', 'kind': 'text', 'answer': '2'})
    assert response.status_code == 200
    assert response.json() == {'verdict': 'correct', 'detail': None}
    assert grades == [(prepared, 'u1', 'q1', 'numeric', '2')]
    assert len(records) == 1 and records[0]['item'] == 'q1'


def test_literal_widget_example_does_not_require_keys(prepared):
    md = '> ````markdown\n> ```widget:quiz\n> {}\n> ```\n> ````\n\n' + widget(kind='text')
    assert lessons.lesson_save('u1', md)['ok']
    assert [obj['id'] for _, obj, error, _ in lint.extract_widgets(md) if not error] == ['q1']
    assert store.read_json(prepared.lesson_keys('u1'))['items'] == {}


def test_progress_done_and_viewer_failure(prepared, monkeypatch):
    course_module = pytest.importorskip('study_harness.course')
    updates = []
    monkeypatch.setattr(course_module, 'update_progress', lambda *args, **kwargs: updates.append(kwargs))
    assert lessons.lesson_save('u1', '第一课')['ok']
    assert updates == [{'state': 'active'}]
    store.write_json(prepared.progress_json, {'v': 1, 'units': {'u1': {'state': 'done'}}})

    def fail(course):
        raise RuntimeError('端口占用')

    monkeypatch.setattr(viewer_http, 'ensure_viewer', fail)
    result = lessons.lesson_save('u1', '第二课')
    assert result['ok'] and result['url'] is None and '端口占用' in result['viewer_error']
    assert len(updates) == 1


def test_predict_keys(prepared):
    md = '```widget:predict\n' + store.dumps_json({'v': 1, 'id': 'p', 'kind': 'numeric', 'prompt': '预测', 'reveal': '结果'}) + '```'
    assert lessons.lesson_save('u1', md, {'p': {'kind': 'predict', 'expected': '2'}})['ok']
    assert lessons.lesson_save('u1', md, {'p': {'kind': 'numeric', 'expected': '2'}})['ok']
    assert not lessons.lesson_save('u1', md, {'p': {'kind': 'vector', 'expected': ['2']}})['ok']
