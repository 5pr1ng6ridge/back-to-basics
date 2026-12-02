import builtins

import pytest

from study_harness import attempts, schemas, store


def test_record_schema_and_seen(course):
    a = attempts.record(course, unit='u1', item='q1', kind='numeric', answer='2', verdict='correct', checker='sympy', via='viewer')
    b = attempts.record(course, unit='u1', item='u1/q2', kind='text', answer='思考', verdict='pending', checker='none', via='chat')
    assert a['item'] == 'u1/q1' and not a['seen']
    assert b['item'] == 'u1/q2' and b['seen']
    assert a['at'] == '2026-10-21T10:00:00+08:00'
    assert all(schemas.validate_state('attempt', row) == [] for row in store.read_jsonl(course.attempts_jsonl))
    assert attempts.pending_count(course) == 1
    assert len(attempts.pending(course, mark_seen=False)) == 1
    assert len(attempts.pending(course)) == 1
    assert attempts.pending_count(course) == 0
    assert all(row['seen'] for row in store.read_jsonl(course.attempts_jsonl))


def test_pending_limit_only_marks_delivered(course, monkeypatch):
    for i in range(12):
        monkeypatch.setenv('STUDY_NOW', f'2026-10-21T10:00:{i:02d}+08:00')
        attempts.record(course, unit='u1', item=f'q{i}', kind='text', answer='答', verdict='pending', checker='none', via='viewer')
    expected = [f'u1/q{i}' for i in range(11, 1, -1)]
    assert [row['item'] for row in attempts.pending(course, mark_seen=False, limit=10)] == expected
    assert attempts.pending_count(course) == 12
    assert attempts.pending(course, limit=0) == []
    assert attempts.pending_count(course) == 12
    delivered = attempts.pending(course, limit=10)
    assert [row['item'] for row in delivered] == expected
    assert all(not row['seen'] for row in delivered)
    remaining = [row for row in store.read_jsonl(course.attempts_jsonl) if not row['seen']]
    assert [row['item'] for row in remaining] == ['u1/q0', 'u1/q1']
    assert [row['item'] for row in attempts.pending(course, limit=10)] == ['u1/q1', 'u1/q0']
    assert attempts.pending(course, limit=10) == []
    assert attempts.pending_count(course) == 0


@pytest.mark.parametrize('limit', [-1, 1.5, True])
def test_pending_invalid_limit(course, limit):
    with pytest.raises(ValueError):
        attempts.pending(course, limit=limit)


def test_pending_mcp_default_still_delivers_all(course):
    for i in range(12):
        attempts.record(course, unit='u1', item=f'q{i}', kind='text', answer='答', verdict='pending', checker='none', via='viewer')
    rows = attempts.attempts_pending()['attempts']
    assert [row['item'] for row in rows] == [f'u1/q{i}' for i in range(12)]
    assert attempts.pending_count(course) == 0


def test_grading_precedence_and_manual(course, monkeypatch):
    mathcheck = pytest.importorskip('study_harness.mathcheck')
    calls = []

    def check(kind, answer, expected, **kwargs):
        calls.append((kind, expected, kwargs))
        return {'ok': answer == expected, 'partial': False, 'detail': '判定'}

    monkeypatch.setattr(mathcheck, 'check', check)
    store.write_json(course.lesson_keys('u1'), {'v': 1, 'unit': 'u1', 'items': {'q': {'kind': 'numeric', 'expected': '2', 'tol': 0.1, 'vars': ['x']}}})
    assert attempts.attempt_record('u1', 'q', 'numeric', 'wrong', expected='other', verdict='correct')['checker'] == 'agent'
    assert calls == []
    assert attempts.attempt_record('u1', 'q', 'numeric', '3', expected='3')['verdict'] == 'correct'
    assert calls[-1][1] == '3'
    assert attempts.attempt_record('u1', 'q', 'numeric', '2')['verdict'] == 'correct'
    assert calls[-1][1:] == ('2', {'vars': ['x'], 'tol': 0.1})
    assert attempts.attempt_record('u1', 'missing', 'numeric', '2')['verdict'] == 'pending'
    for kind in ('text', 'explain', 'proof', 'elimination'):
        before = len(calls)
        assert attempts.attempt_record('u1', 'q', kind, '2', expected='2')['verdict'] == 'pending'
        assert len(calls) == before
    assert attempts.attempt_record('u1', 'q', 'text', '2', verdict='correct')['checker'] == 'agent'


def test_partial_exact_and_actual_math(course, monkeypatch):
    mathcheck = pytest.importorskip('study_harness.mathcheck')
    assert attempts._grade('numeric', '3/2', '1.5')['verdict'] == 'correct'
    assert attempts._grade('mcq', 'a', 'a')['checker'] == 'exact'
    monkeypatch.setattr(mathcheck, 'check', lambda *a, **kw: {'ok': False, 'partial': True, 'detail': '部分分量正确'})
    assert attempts._grade('vector', ['1', '2'], ['1', '3'])['verdict'] == 'partial'


def test_unresolved_expression_pending_from_keys_and_chat(course):
    store.write_json(course.lesson_keys('u1'), {'items': {'q': {'kind': 'expr', 'expected': '20-x', 'vars': ['x']}}})
    grade = attempts.grade_with_keys(course, 'u1', 'q', 'expr', 'abs(x-20)')
    assert grade['verdict'] == 'pending'
    assert grade['checker'] == 'sympy'
    assert '未能证明' in grade['detail']
    row = attempts.attempt_record('u1', 'q', 'expr', 'abs(x-20)', expected='20-x')
    assert row['verdict'] == 'pending'
    assert row['checker'] == 'sympy'
    assert row['detail'] == grade['detail']
    assert schemas.validate_state('attempt', store.read_jsonl(course.attempts_jsonl)[0]) == []
    assert attempts._grade('expr', '(x+1)^2', 'x^2+2x+1')['verdict'] == 'correct'
    assert attempts._grade('expr', 'sqrt(x^2)', 'x')['verdict'] == 'incorrect'


def test_attempt_record_warns_when_lesson_is_missing(course):
    row = attempts.attempt_record('u1', 'q', 'text', '我的答案')
    assert len(row['warnings']) == 1
    assert '单元 u1 还没有讲义' in row['warnings'][0]
    assert '不会显示在讲义里' in row['warnings'][0]
    assert store.read_jsonl(course.attempts_jsonl) == [{key: value for key, value in row.items() if key != 'warnings'}]


def test_attempt_record_warns_when_widget_is_missing(course):
    store.atomic_write_text(course.lesson_md('u1'), '## 热身\n\n题目没有写成组件。')
    row = attempts.attempt_record('u1', 'u1/q', 'text', '我的答案')
    assert row['item'] == 'u1/q'
    assert row['warnings'] == [
        '讲义里没有 id 为 q 的题目组件：作答已记下，但不会显示在讲义里。'
        '要让它留在讲义里，先用 lesson_save(mode="section") 把这道题写成组件，再用同一个 id 记录。',
    ]
    assert store.read_jsonl(course.attempts_jsonl) == [{key: value for key, value in row.items() if key != 'warnings'}]


@pytest.mark.parametrize('item', ['q', 'u1/q'])
def test_attempt_record_does_not_warn_for_lesson_widget(course, item):
    store.atomic_write_text(course.lesson_md('u1'), '```widget:quiz\n{"v":1,"id":"q","prompt":"为什么？","kind":"text"}\n```')
    row = attempts.attempt_record('u1', item, 'text', '我的答案')
    assert row['item'] == 'u1/q'
    assert 'warnings' not in row
    assert store.read_jsonl(course.attempts_jsonl) == [row]


def test_pending_enrichment(course):
    store.atomic_write_text(course.lesson_md('u1'), '```widget:quiz\n{"v":1,"id":"q","prompt":"为什么？","kind":"text"}\n```')
    attempts.record(course, unit='u1', item='q', kind='text', answer='因为', verdict='pending', checker='none', via='viewer')
    rows = attempts.attempts_pending()['attempts']
    assert rows[0]['prompt'] == '为什么？'
    assert attempts.attempts_pending() == {'attempts': []}


def test_missing_mathcheck_pending(monkeypatch):
    original = builtins.__import__

    def blocked(name, globals=None, locals=None, fromlist=(), level=0):
        if level == 1 and 'mathcheck' in fromlist:
            raise ImportError('not ready')
        return original(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, '__import__', blocked)
    assert attempts._grade('numeric', '2', '2')['verdict'] == 'pending'
    assert '暂不可用' in attempts._grade('numeric', '2', '2')['detail']


def test_predict_text_never_graded(course):
    store.atomic_write_text(course.lesson_md('u1'), '```widget:predict\n{"v":1,"id":"p","kind":"text","prompt":"预测","reveal":"结果"}\n```')
    store.write_json(course.lesson_keys('u1'), {'items': {'p': {'kind': 'predict', 'expected': 'a'}}})
    assert attempts.grade_with_keys(course, 'u1', 'p', 'predict', 'a')['verdict'] == 'pending'


def test_latest_by_item_restores_viewer_answer_with_chat_review(course, monkeypatch):
    def submit(item, answer, via='viewer', verdict='pending', detail=None):
        return attempts.record(course, unit='u1', item=item, kind='text', answer=answer,
                               via=via, verdict=verdict, checker='agent' if via == 'chat' else 'none', detail=detail)

    submit('q1', 'first')
    submit('q1', 'second')
    monkeypatch.setenv('STUDY_NOW', '2026-10-21T11:00:00+08:00')
    reviewed = submit('q1', {'chat': 'tutor explanation', 'viewer': 'stale'}, via='chat', verdict='correct', detail='已审阅')
    submit('only-chat', 'chat answer', via='chat', verdict='partial')
    attempts.record(course, unit='u2', item='q1', kind='text', answer='other unit',
                    via='viewer', verdict='pending', checker='none')
    items = attempts.latest_by_item(course, 'u1')
    assert items['q1'] == {'answer': 'second', 'verdict': 'correct', 'detail': '已审阅',
                           'at': reviewed['at'], 'count': 2, 'reviewed': True, 'from_chat': False}
    assert items['only-chat'] == {'answer': 'chat answer', 'verdict': 'partial', 'detail': None,
                                  'at': reviewed['at'], 'count': 0, 'reviewed': True, 'from_chat': True}
    assert attempts.pending_count(course) == 3
    submit('q1', 'third')
    submit('only-chat', '', via='viewer')
    items = attempts.latest_by_item(course, 'u1')
    assert items['q1'] == {'answer': 'third', 'verdict': 'pending', 'detail': None,
                           'at': reviewed['at'], 'count': 3, 'reviewed': False, 'from_chat': False}
    assert items['only-chat']['answer'] == '' and not items['only-chat']['from_chat']
    assert attempts.latest_by_item(course, 'absent') == {}


def test_pending_explicit_course_does_not_switch_current(course):
    from study_harness import context
    other = context.Course(course.study, 'other')
    store.write_yaml(other.course_yaml, {**course.meta(), 'id': 'other'})
    for target in (course, other):
        attempts.record(target, unit='u1', item='q', kind='text', answer=target.id,
                        verdict='pending', checker='none', via='viewer')
    course.study.set_active('demo')
    assert attempts.attempts_pending(course='other')['attempts'][0]['answer'] == 'other'
    assert context.get_course().id == 'demo'
    assert attempts.pending_count(course) == 1 and attempts.pending_count(other) == 0
