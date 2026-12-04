import json
import os
import subprocess
import sys

import pytest

from study_harness import attempts, hooks_cli, paths, store, teaching


def invoke(event, cwd, **fields):
    env = {**os.environ, 'PYTHONUTF8': '0', 'PYTHONIOENCODING': 'cp936', 'STUDY_NOW': '2026-10-21T10:00:00+08:00'}
    body = {'cwd': str(cwd), 'session_id': 'session-demo', **fields}
    return subprocess.run([sys.executable, '-m', 'study_harness.hooks_cli', event], input=json.dumps(body, ensure_ascii=False).encode('utf-8'),
                          capture_output=True, env=env, timeout=15)


def test_session_start_context(course):
    store.write_yaml(course.outline_yaml, {'v': 1, 'course': course.id, 'units': [
        {'id': 'u1', 'title': '消元的矩阵表示', 'pages': {'sid': 'demo-book', 'printed': [78, 80]}},
    ]})
    store.write_json(course.progress_json, {'v': 1, 'units': {}, 'bookmark': {'unit': 'u1', 'anchor': '形式定义', 'step': 'formal', 'note': '下次证明', 'at': paths.now_iso()}})
    store.write_json(course.study.srs_json, {'v': 1, 'cards': {
        'a:explain': {'note': 'a', 'type': 'explain', 'fsrs': {'due': '2026-10-20T00:00:00+08:00'}},
        'b:explain': {'note': 'b', 'type': 'explain', 'fsrs': {'due': '2026-10-22T00:00:00+08:00'}},
    }})
    attempts.record(course, unit='u1', item='q', kind='text', answer='答', verdict='pending', checker='none', via='viewer')
    result = invoke('session-start', course.study.root, hook_event_name='SessionStart', source='startup')
    assert result.returncode == 0 and result.stderr == b''
    body = json.loads(result.stdout.decode('utf-8'))['hookSpecificOutput']
    assert body['hookEventName'] == 'SessionStart'
    text = body['additionalContext']
    prompt, status = text.split('\n\n上次使用课程：', 1)
    assert prompt.startswith('教学守则（') and teaching.main_prompt(course.study.root).strip() in prompt
    assert len('上次使用课程：' + status) <= 1500
    for value in ('demo', '演示课程', 'u1', '消元的矩阵表示', '形式定义', 'formal', '下次证明', '2026-10-21', 'course_get()', '卡片：1', '作答：1'):
        assert value in text
    assert attempts.pending_count(course) == 1


def test_session_start_teaching_limit_and_sidebar_skip(course, monkeypatch):
    root = course.study.root
    prompt = ''.join(f'第{i:02d}条 ' + '守' * 94 + '\n' for i in range(80))
    assert len(prompt) == 8000
    teaching.set_main(root, prompt)
    status_lines = [f'课程{i}：' + '状态' * 50 for i in range(30)]
    monkeypatch.setattr(hooks_cli, '_status', lambda *_: status_lines)

    def start():
        return hooks_cli.handle('session-start', {'cwd': str(root)})['hookSpecificOutput']['additionalContext']

    monkeypatch.delenv('STUDY_DESK_CHAT', raising=False)
    text = start()
    rules, status = text.split('\n\n上次使用课程：', 1)
    lines = rules.splitlines()
    assert len(text) < 10000 and lines[0].startswith('教学守则（')
    assert 0 < len(lines[1:-1]) < 80 and lines[1:-1] == prompt.splitlines()[:len(lines) - 2]
    assert 'teaching_mode()' in lines[-1]
    assert status.splitlines()[-30:] == status_lines
    monkeypatch.setenv('STUDY_DESK_CHAT', '1')
    status_only = '上次使用课程：' + status
    assert start() == status_only
    compacted = hooks_cli.handle('session-start', {'cwd': str(root), 'source': 'compact'})
    assert compacted['hookSpecificOutput']['additionalContext'] == text
    monkeypatch.delenv('STUDY_DESK_CHAT')

    def broken(_):
        raise OSError('无法读取')

    monkeypatch.setattr(teaching, 'main_prompt', broken)
    assert start() == status_only


def test_prompt_submit_previews_without_consuming_full_records(course):
    originals = []
    for i in range(12):
        kind = 'text' if i % 2 == 0 else 'elimination'
        answer = '证明' * 200 + f'结论{i}' if kind == 'text' else {
            'ops': [{'op': 'eliminate', 'i': 2, 'j': 1, 'l': str(j)} for j in range(20)],
            'result': [['1', '0'], ['0', str(i)]],
        }
        originals.append(attempts.record(course, unit='u1', item=f'q{i}', kind=kind, answer=answer,
                                        verdict='pending', checker='none', via='viewer', detail='需要导师' * 100))
    previews = []
    for _ in range(2):
        result = invoke('prompt-submit', course.study.root, hook_event_name='UserPromptSubmit', prompt='继续')
        assert result.returncode == 0 and result.stderr == b''
        body = json.loads(result.stdout.decode('utf-8'))['hookSpecificOutput']
        assert body['hookEventName'] == 'UserPromptSubmit'
        text = body['additionalContext']
        assert '截断预览' in text and '先调用 attempts_pending(course="demo") 取回各课程全部完整作答' in text
        rows = [json.loads(line) for line in text.splitlines()[1:]]
        assert len(rows) == 10 and all(len(row['answer']) == 120 for row in rows)
        assert all(len(row['detail']) == 240 for row in rows)
        previews.append(rows)
        assert attempts.pending_count(course) == 12
        assert store.read_jsonl(course.attempts_jsonl) == originals
    assert previews[0] == previews[1]
    retrieved = attempts.attempts_pending()['attempts']
    assert len(retrieved) == 12
    assert [{key: row[key] for key in original} for row, original in zip(retrieved, originals)] == originals
    assert attempts.pending_count(course) == 0
    assert attempts.attempts_pending() == {'attempts': []}
    result = invoke('prompt-submit', course.study.root, hook_event_name='UserPromptSubmit', prompt='继续')
    assert result.returncode == 0 and result.stdout == b''


@pytest.mark.parametrize('tool,key', [('Write', 'file_path'), ('Edit', 'file_path'), ('MultiEdit', 'file_path'), ('NotebookEdit', 'notebook_path')])
def test_guard_denies_state_only(course, tool, key):
    result = invoke('guard', course.study.root, hook_event_name='PreToolUse', tool_name=tool, tool_input={key: str(course.dir / 'state.json')}, tool_use_id='tool-1')
    output = json.loads(result.stdout.decode('utf-8'))['hookSpecificOutput']
    assert output['hookEventName'] == 'PreToolUse' and output['permissionDecision'] == 'deny'
    assert 'lesson_save' in output['permissionDecisionReason']
    result = invoke('guard', course.study.root, tool_name=tool, tool_input={key: '.study/demo/new.json'})
    assert json.loads(result.stdout.decode('utf-8'))['hookSpecificOutput']['permissionDecision'] == 'deny'
    result = invoke('guard', course.study.root, tool_name=tool, tool_input={key: str(course.study.root / '笔记.md')})
    assert result.stdout == b'' and result.returncode == 0
    result = invoke('guard', course.study.root, tool_name=tool, tool_input={key: str(course.study.root / '.study-other/state.json')})
    assert result.stdout == b''


def _patch(*headers):
    return '*** Begin Patch\n' + ''.join(f'{h}\n@@\n-old\n+new\n' for h in headers) + '*** End Patch\n'


def test_guard_reads_codex_patches(course):
    def decision(tool, tool_input):
        result = invoke('guard', course.study.root, hook_event_name='PreToolUse', tool_name=tool, tool_input=tool_input)
        assert result.returncode == 0
        return json.loads(result.stdout)['hookSpecificOutput']['permissionDecision'] if result.stdout else None

    assert decision('apply_patch', {'command': _patch('*** Update File: 10-概念与定理/点积.md')}) is None
    assert decision('apply_patch', {'command': _patch('*** Update File: 笔记.md', '*** Update File: .study/demo/progress.json')}) == 'deny'
    assert decision('apply_patch', {'command': _patch(f'*** Add File: {course.dir / "x.json"}')}) == 'deny'
    assert decision('apply_patch', {'command': _patch('*** Update File: 笔记.md\n*** Move to: .study/state.json')}) == 'deny'
    assert decision('apply_patch', _patch('*** Delete File: .study/state.json')) == 'deny'
    heredoc = "apply_patch <<'EOF'\n" + _patch('*** Update File: .study/state.json') + 'EOF\n'
    assert decision('Bash', {'command': heredoc}) == 'deny'
    assert decision('Bash', {'command': 'cat .study/state.json'}) is None


def test_sync_notices_reach_the_tutor_once(course):
    from study_harness import vault_sync
    (course.study.root / '.git').mkdir()
    vault_sync._write_status(course.study.root, {'state': 'conflict', 'conflict_files': ['10-概念与定理/点积.md']},
                             [{'at': paths.now_iso(), 'path': '10-概念与定理/点积.md', 'sections': ['我的理解'], 'seen': False}])
    first = invoke('prompt-submit', course.study.root, hook_event_name='UserPromptSubmit', prompt='继续')
    text = json.loads(first.stdout.decode('utf-8'))['hookSpecificOutput']['additionalContext']
    assert '笔记同步冲突' in text and '已从学习者版本恢复' in text and '点积.md（我的理解）' in text
    again = invoke('prompt-submit', course.study.root, hook_event_name='UserPromptSubmit', prompt='继续')
    assert again.returncode == 0 and again.stdout == b''
    start = invoke('session-start', course.study.root, hook_event_name='SessionStart', source='startup')
    text = json.loads(start.stdout.decode('utf-8'))['hookSpecificOutput']['additionalContext']
    assert '笔记同步冲突' in text and '已从学习者版本恢复' not in text
    vault_sync._write_status(course.study.root, {'state': 'push-failed', 'message': 'remote rejected'})
    failed = invoke('prompt-submit', course.study.root, hook_event_name='UserPromptSubmit', prompt='继续')
    assert '笔记同步中断：remote rejected' in json.loads(failed.stdout.decode('utf-8'))['hookSpecificOutput']['additionalContext']


def test_session_end_and_outside_vault(course, tmp_path):
    result = invoke('session-end', course.study.root, hook_event_name='SessionEnd', reason='prompt_input_exit')
    assert result.returncode == 0 and result.stdout == b'' and result.stderr == b''
    assert store.read_jsonl(course.sessions_jsonl) == [{'at': paths.now_iso(), 'event': 'end', 'session_id': 'session-demo', 'reason': 'prompt_input_exit'}]
    outside = tmp_path / 'outside'
    outside.mkdir()
    for event in ('session-start', 'prompt-submit', 'guard', 'session-end'):
        result = invoke(event, outside)
        assert result.returncode == 0 and result.stdout == b'' and result.stderr == b''


def test_bad_input_never_crashes():
    result = subprocess.run([sys.executable, '-m', 'study_harness.hooks_cli', 'session-start'], input=b'not-json', capture_output=True, timeout=15)
    assert result.returncode == 0 and result.stdout == b'' and result.stderr == b''


def test_lightweight_imports(course):
    code = 'import sys; from study_harness.hooks_cli import handle; handle("session-start", {"cwd": ' + repr(str(course.study.root)) + '}); assert not any(m in sys.modules for m in ("sympy", "pypdfium2", "study_harness.viewer_http", "study_harness.mathcheck", "mcp", "study_harness.context", "study_harness.course"))'
    result = subprocess.run([sys.executable, '-c', code], capture_output=True, timeout=15)
    assert result.returncode == 0, result.stderr.decode('utf-8', errors='replace')


@pytest.mark.parametrize('legacy', [False, True])
def test_multi_course_context_and_previews(course, legacy):
    from study_harness import context, tracks
    other = context.Course(course.study, 'calculus')
    store.write_yaml(other.course_yaml, {**course.meta(), 'id': 'calculus', 'title': '微积分'})
    tracks.track_create('dimension', '维数', '理解维数', ['基', '维数'])
    track = course.study.course('dimension')
    store.write_json(track.progress_json, {'v': 1, 'units': {'s1': {'state': 'done'}, 's2': {'state': 'ready'}}})
    store.write_json(course.study.state_json, {'active' if legacy else 'last': 'calculus'})
    if legacy:
        old = course.dir / 'materials' / 'demo-book' / 'index.json'
        store.write_json(old, course.index('demo-book'))
        course.index_json('demo-book').unlink()
    for target in (course, other, track):
        attempts.record(target, unit='u1', item='q', kind='text', answer=target.id,
                        verdict='pending', checker='none', via='viewer')
    result = invoke('session-start', course.study.root)
    assert result.stderr == b'' and result.returncode == 0
    text = json.loads(result.stdout)['hookSpecificOutput']['additionalContext']
    assert '上次使用课程：calculus' in text
    for value in ('demo', 'calculus', '支线「维数」：1/2 站', 'course_open(course=...)'):
        assert value in text
    assert '开放问题' not in text
    result = invoke('prompt-submit', course.study.root)
    text = json.loads(result.stdout)['hookSpecificOutput']['additionalContext']
    rows = [json.loads(line) for line in text.splitlines()[1:]]
    assert {row['course'] for row in rows} == {'demo', 'calculus', 'dimension'}
    for target in (course, other, track):
        assert f'attempts_pending(course="{target.id}")' in text
        assert attempts.pending_count(target) == 1


def test_empty_vault_hooks_and_corrupt_state(course):
    course.course_yaml.unlink()
    result = invoke('session-start', course.study.root)
    assert result.returncode == 0 and result.stderr == b''
    assert '尚无课程' in json.loads(result.stdout)['hookSpecificOutput']['additionalContext']
    for event in ('prompt-submit', 'session-end'):
        result = invoke(event, course.study.root)
        assert result.returncode == 0 and result.stdout == result.stderr == b''
    store.atomic_write_text(course.study.state_json, '{broken')
    result = invoke('session-start', course.study.root)
    assert result.returncode == 0 and result.stdout == result.stderr == b''


def memoh(event, root, state, session='sess-1', vaults=None, **fields):
    """Run `study-hook memoh` the way Memoh does: request on stdin, hook cwd = workspace root."""
    env = {**os.environ, 'STUDY_VAULTS': str(root) if vaults is None else vaults, 'STUDY_MEMOH_STATE': str(state),
           'STUDY_NOW': '2026-10-21T10:00:00+08:00', 'MEMOH_HOOK_EVENT': event}
    env.pop('STUDY_ROOT', None)
    body = {'version': 1, 'event': event, 'session_id': session, 'workspace': {'cwd': str(root.parent)}, **fields}
    result = subprocess.run([sys.executable, '-m', 'study_harness.hooks_cli', 'memoh'], cwd=root.parent, env=env,
                            input=json.dumps(body, ensure_ascii=False).encode('utf-8'), capture_output=True, timeout=15)
    assert result.returncode == 0 and result.stderr == b''
    return json.loads(result.stdout) if result.stdout.strip() else None


def test_memoh_study_sessions_get_rules_status_and_sync(course, tmp_path):
    root, state = course.study.root, tmp_path / 'memoh-state'
    (root / 'AGENTS.md').write_text('# 导师守则\n- 永远属于学习者的段落不得代写\n', encoding='utf-8')
    teaching.set_main(root, '先让学习者选明今天的目标。')
    (root / '.git').mkdir()
    attempts.record(course, unit='u1', item='q', kind='text', answer='答', verdict='pending', checker='none', via='viewer')
    request = root / '.git' / 'study-sync.request'

    pointer = memoh('BeforePromptBuild', root, state, turn={'message_count': 0})['append_system_section']
    assert [s['id'] for s in pointer] == ['study-pointer'] and str(root) in pointer[0]['text'] and 'AGENTS.md' in pointer[0]['text']
    assert memoh('UserMessageReceived', root, state, extra={'query': '继续'}) is None
    assert memoh('TurnEnd', root, state) is None and not request.exists()
    assert memoh('PostToolUse', root, state, tool={'name': 'exec', 'input': {'command': 'ls'}}) is None
    assert memoh('BeforePromptBuild', root, state)['append_system_section'][0]['id'] == 'study-pointer'

    assert memoh('PostToolUse', root, state, tool={'name': 'study_course_list', 'input': {}, 'result': {'courses': []}}) is None
    sections = {s['id']: s for s in memoh('BeforePromptBuild', root, state)['append_system_section']}
    assert set(sections) == {'study-rules', 'study-status'}
    rules = sections['study-rules']['text']
    assert 'read 打开图片' in rules and '教学守则（' in rules
    assert rules.index('永远属于学习者的段落不得代写') < rules.index('先让学习者选明今天的目标。')
    assert sections['study-rules']['cache'] == 'stable' and sections['study-status']['cache'] == 'dynamic'
    assert 'demo' in sections['study-status']['text'] and '未读阅读器作答：1' in sections['study-status']['text']
    assert memoh('BeforePromptBuild', root, state, session='sess-2')['append_system_section'][0]['id'] == 'study-pointer'

    context = memoh('UserMessageReceived', root, state, extra={'query': '继续'})['append_context']
    assert 'attempts_pending(course="demo")' in context and attempts.pending_count(course) == 1
    assert memoh('TurnEnd', root, state) is None and request.exists()


def test_memoh_guard_blocks_study_state_writes(course, tmp_path):
    root, state = course.study.root, tmp_path / 'memoh-state'
    rel = f'{root.name}/.study/demo/progress.json'  # Memoh strips the /data prefix

    def decision(event, workdir=None, **extra):
        fields = {'extra': extra}
        if workdir:
            fields['workspace'] = {'cwd': str(workdir)}
        out = memoh(event, root, state, **fields)
        if out:
            assert out['decision'] == 'deny' and 'study_lesson_save' in out['reason']
        return out and out['decision']

    assert decision('BeforeFileWrite', path=rel, bytes=10) == 'deny'
    assert decision('BeforeFileWrite', path=str(course.dir / 'state.json')) == 'deny'
    assert decision('BeforeFileWrite', workdir=root, path='.study/new.json') == 'deny'
    assert decision('BeforeFileWrite', path=f'{root.name}/笔记.md') is None
    assert decision('BeforeFileWrite', path=f'{root.name}/.study-other/state.json') is None
    files = [{'operation': 'modify', 'path': f'{root.name}/笔记.md'}]
    assert decision('BeforeFileWrite', operation='apply_patch', files=files) is None
    files.append({'operation': 'add', 'path': f'{root.name}/.study/x.json'})
    assert decision('BeforeFileWrite', operation='apply_patch', files=files) == 'deny'
    heredoc = "apply_patch <<'EOF'\n" + _patch('*** Update File: .study/state.json') + 'EOF\n'
    assert decision('BeforeWorkspaceCommand', command=heredoc, work_dir=str(root)) == 'deny'
    assert decision('BeforeWorkspaceCommand', command='cat .study/state.json', work_dir=str(root)) is None


def test_memoh_patch_move_destination_is_checked_before_execution(course, tmp_path):
    root, state = course.study.root, tmp_path / 'memoh-state'
    for destination in ('.study/state.json', str(course.dir / 'state.json')):
        patch = _patch(f'*** Update File: note.md\n*** Move to: {destination}')
        output = memoh('PreToolUse', root, state, tool={'name': 'apply_patch', 'input': {'patch': patch}})
        assert output['decision'] == 'deny'
    patch = _patch('*** Update File: note.md\n*** Move to: renamed.md')
    assert memoh('PreToolUse', root, state, tool={'name': 'apply_patch', 'input': {'patch': patch}}) is None


def test_memoh_hooks_stay_quiet_without_vaults(course, tmp_path):
    root, state = course.study.root, tmp_path / 'memoh-state'
    for event, fields in [('BeforePromptBuild', {}), ('PostToolUse', {'tool': {'name': 'study_course_list'}}),
                          ('BeforeFileWrite', {'extra': {'path': f'{root.name}/.study/x.json'}}), ('TurnEnd', {})]:
        assert memoh(event, root, state, vaults='', **fields) is None
    assert not state.exists()
    result = subprocess.run([sys.executable, '-m', 'study_harness.hooks_cli', 'memoh'], input=b'not-json',
                            capture_output=True, timeout=15)
    assert result.returncode == 0 and result.stdout == result.stderr == b''
