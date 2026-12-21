import asyncio
import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from starlette.testclient import TestClient

from study_harness import attempts, context, course as course_module, paths, store, teaching, viewer_http


@pytest.fixture
def prepared(course):
    store.write_yaml(course.outline_yaml, {'v': 1, 'course': course.id, 'units': [
        {'id': 'u1', 'title': '消元', 'pages': {'sid': 'demo-book', 'printed': [78, 80]}},
        {'id': 'u2', 'title': '第二课', 'pages': {'sid': 'demo-book', 'printed': [81, 82]}},
    ]})
    store.atomic_write_text(course.lesson_md('u1'), '## 练习\n```widget:quiz\n{"v":1,"id":"q","prompt":"求数值","kind":"numeric"}\n```')
    store.write_json(course.lesson_keys('u1'), {'v': 1, 'unit': 'u1', 'items': {'q': {'kind': 'numeric', 'expected': '123456789'}}})
    return course


def test_health_course_and_lesson(prepared):
    with TestClient(viewer_http.create_app(prepared)) as client:
        assert client.get('/health').json() == {'app': 'study-harness', 'root': paths.posix(prepared.study.root), 'version': '0.2.0'}
        response = client.get('/c/demo/api/course').json()
        assert response['course']['materials'][0]['page_count'] == 120
        assert response['units'][0]['has_lesson']
        response = client.get('/c/demo/api/lesson/u1')
        assert set(response.json()) == {'unit', 'title', 'md', 'mtime'}
        assert '123456789' not in response.text
        assert client.get('/c/demo/api/lesson/u2').status_code == 404
        assert client.get('/c/demo/api/lesson/no-unit').status_code == 404


def test_resolve_printed_and_page(prepared, monkeypatch, tmp_path):
    pages = pytest.importorskip('study_harness.pages')
    png = tmp_path / 'page.png'
    store.atomic_write_bytes(png, b'\x89PNG\r\n\x1a\n')
    threads = []

    def render(course, sid, pdf):
        threads.append(threading.current_thread().name)
        assert course.study == prepared.study and sid == 'demo-book' and pdf == 98
        return png

    monkeypatch.setattr(pages, 'render_page', render)
    with TestClient(viewer_http.create_app(prepared)) as client:
        data = client.get('/api/resolve/demo-book/78').json()
        assert data['pdf'] == 98 and data['section'] == '2.3'
        assert data['label'] == 'Demo §2.3 p.78'
        assert client.get('/api/resolve/demo-book/999').status_code == 404
        assert client.get('/api/resolve/no-book/1').status_code == 404
        assert client.get('/api/printed/demo-book/98').json()['printed'] == '78'
        assert client.get('/api/printed/demo-book/1').json()['printed'] is None
        assert client.get('/api/printed/demo-book/121').status_code == 404
        response = client.get('/api/page/demo-book/98.png')
        assert response.status_code == 200 and response.headers['content-type'] == 'image/png'
        assert threads and 'AnyIO' in threads[0]
        assert client.get('/api/page/demo-book/999.png').status_code == 404


def test_attempt_grading_and_no_key_leak(prepared):
    pytest.importorskip('study_harness.mathcheck')
    with TestClient(viewer_http.create_app(prepared)) as client:
        # The client's kind cannot override the widget's own kind.
        response = client.post('/c/demo/api/attempt', json={'unit': 'u1', 'item': 'q', 'kind': 'text', 'answer': '123456789'})
        assert response.json()['verdict'] == 'correct'
        assert set(response.json()) == {'verdict', 'detail'}
        assert '123456789' not in response.text
        response = client.post('/c/demo/api/attempt', json={'unit': 'u1', 'item': 'q', 'kind': 'numeric', 'answer': '0'})
        assert response.json()['verdict'] == 'incorrect'
        assert '123456789' not in response.text
        for body in ({'unit': 'u1', 'item': 'missing', 'kind': 'numeric', 'answer': '0'},
                     {'unit': 'u404', 'item': 'q', 'kind': 'numeric', 'answer': '0'}, {}, []):
            assert client.post('/c/demo/api/attempt', json=body).status_code == 400
        assert client.post('/c/demo/api/attempt', content='invalid').status_code == 400
    assert attempts.pending_count(prepared) == 2
    assert all(row['kind'] == 'numeric' and row['via'] == 'viewer' for row in attempts.pending(prepared, mark_seen=False))


def test_static_fallback_assets_and_traversal(prepared, monkeypatch, tmp_path):
    dist = tmp_path / 'dist'
    monkeypatch.setattr(paths, 'VIEWER_DIST', dist)
    with TestClient(viewer_http.create_app(prepared)) as client:
        response = client.get('/')
        assert '阅读器尚未构建' in response.text and 'npm install' in response.text
        store.atomic_write_text(dist / 'index.html', '<h1>阅读器</h1>')
        store.atomic_write_text(dist / 'assets/app.js', 'let ready = true;')
        store.atomic_write_text(tmp_path / 'secret.txt', 'SECRET')
        assert '阅读器' in client.get('/').text
        assert 'ready' in client.get('/assets/app.js').text
        response = client.get('/assets/%2e%2e/%2e%2e/secret.txt')
        assert response.status_code == 404 and 'SECRET' not in response.text


def test_sse_changes_ping_and_disconnect(prepared, monkeypatch):
    async def run():
        class Request:
            disconnected = False

            async def is_disconnected(self):
                return self.disconnected

        request = Request()
        times = iter([0, 16, 16, 16, 16])
        from types import SimpleNamespace
        monkeypatch.setattr(viewer_http, 'time', SimpleNamespace(monotonic=lambda: next(times, 16)))
        original_mtime = prepared.lesson_md('u1').stat().st_mtime
        ticks = 0

        async def tick(delay):
            nonlocal ticks
            assert delay == 0.5
            ticks += 1
            if ticks == 1:
                store.atomic_write_text(prepared.lesson_md('u1'), '更新')
                import os
                os.utime(prepared.lesson_md('u1'), (original_mtime + 2, original_mtime + 2))
                store.write_json(prepared.progress_json, {'v': 1, 'units': {'u1': {'state': 'active'}}, 'bookmark': None})
            else:
                request.disconnected = True

        monkeypatch.setattr(viewer_http.asyncio, 'sleep', tick)
        stream = viewer_http._events(request, prepared)
        lesson_event = await anext(stream)
        progress_event = await anext(stream)
        ping_event = await anext(stream)
        assert lesson_event.startswith('event: lesson\n') and 'u1' in lesson_event
        assert progress_event.startswith('event: progress\n') and 'bookmark' in progress_event
        assert ping_event.startswith('event: ping\n')
        with pytest.raises(StopAsyncIteration):
            await anext(stream)

    # Do not patch time.monotonic globally before starting asyncio's event loop.
    asyncio.run(run())


def test_sse_endpoint_headers(prepared, monkeypatch):
    async def finite(*args):
        yield 'event: ping\ndata: {}\n\n'

    monkeypatch.setattr(viewer_http, '_events', finite)
    with TestClient(viewer_http.create_app(prepared)) as client:
        response = client.get('/c/demo/api/events')
        assert response.headers['content-type'].startswith('text/event-stream')
        assert 'event: ping' in response.text


def test_ensure_viewer_real_ephemeral(prepared):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    meta = prepared.study.vault_config()
    meta['viewer'] = {'port': port}
    store.write_yaml(prepared.study.vault_yaml, meta)
    try:
        base = viewer_http.ensure_viewer(prepared)
        assert base == f'http://127.0.0.1:{port}'
        assert viewer_http.ensure_viewer(prepared) == base
        assert viewer_http.ensure_viewer(prepared.study) == base
        other = context.Course(prepared.study, 'other')
        store.write_yaml(other.course_yaml, {**prepared.meta(), 'id': 'other', 'title': '第二门课'})
        assert viewer_http.ensure_viewer(other) == base
        assert viewer_http._probe(base)['root'] == paths.posix(prepared.study.root)
        from urllib.request import ProxyHandler, build_opener
        opener = build_opener(ProxyHandler({}))
        for cid in ('demo', 'other'):
            with opener.open(base + f'/c/{cid}/api/course', timeout=3) as response:
                assert json.load(response)['course']['id'] == cid
    finally:
        entry = viewer_http._servers.pop(port, None)
        if entry:
            entry[0].should_exit = True
            entry[1].join(timeout=3)
            assert not entry[1].is_alive()


def test_port_collision(prepared):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"app":"someone-else"}')

        def log_message(self, *args):
            pass

    server = HTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    meta = prepared.study.vault_config()
    meta['viewer'] = {'port': server.server_port}
    store.write_yaml(prepared.study.vault_yaml, meta)
    try:
        with pytest.raises(RuntimeError, match=r'vault.yaml.*viewer.port'):
            viewer_http.ensure_viewer(prepared)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_multi_course_routes_and_empty_home(prepared, monkeypatch):
    other = context.Course(prepared.study, 'other')
    store.write_yaml(other.course_yaml, {**prepared.meta(), 'id': 'other', 'title': '另一课程', 'materials': []})
    store.write_yaml(other.outline_yaml, {'v': 1, 'course': 'other', 'units': [{'id': 'u1', 'title': '另一个单元'}]})
    store.atomic_write_text(other.lesson_md('u1'), '# Other lesson')
    prepared.study.set_active('demo')
    calls = []
    original = course_module.course_summaries

    def summaries(study):
        calls.append(study)
        return original(study)

    monkeypatch.setattr(course_module, 'course_summaries', summaries)
    with TestClient(viewer_http.create_app(prepared.study)) as client:
        data = client.get('/api/courses').json()
        assert calls == [prepared.study]
        assert set(data) == {'last', 'due', 'courses'}
        assert data['last'] == 'demo' and data['due'] == 0
        assert {c['id'] for c in data['courses']} == {'demo', 'other'}
        assert client.get('/c/other/api/course').json()['course'] == {
            'id': 'other', 'title': '另一课程', 'kind': 'course', 'rigor': 'undergrad', 'materials': [],
            'teaching': {'mode': 'interactive', 'modes': teaching.mode_summaries(teaching.modes(prepared.study.root))}, 'math_keys': None}
        assert client.get('/c/other/api/lesson/u1').json()['md'] == '# Other lesson'
        assert prepared.study.active_id() == 'demo'
        for endpoint in ('/api/course', '/api/lesson/u1', '/api/events'):
            assert client.get(endpoint).status_code == 404
        assert client.post('/api/attempt', json={}).status_code == 404
        for endpoint in ('/c/missing/', '/c/missing', '/c/missing/api/course', '/c/missing/api/printed/demo-book/98'):
            assert client.get(endpoint).status_code == 404
        assert client.get('/c/other/api/resolve/demo-book/78').json()['pdf'] == 98
        assert client.get('/c/demo', follow_redirects=False).status_code == 307
        assert client.get('/c/demo?view=1', follow_redirects=False).headers['location'] == '/c/demo/?view=1'
    for cid in prepared.study.course_ids():
        context.Course(prepared.study, cid).course_yaml.unlink()
    with TestClient(viewer_http.create_app(prepared.study)) as client:
        assert client.get('/api/courses').json() == {'last': None, 'due': 0, 'courses': []}
        assert client.get('/').status_code == 200


def test_attempts_endpoint_never_reads_keys(prepared, monkeypatch):
    attempts.record(prepared, unit='u1', item='q', kind='text', answer='learner',
                    verdict='pending', checker='none', via='viewer')
    attempts.record(prepared, unit='u1', item='q', kind='text', answer={'viewer': 'wrong', 'chat': 'review'},
                    verdict='partial', checker='agent', via='chat', detail='补充依据')
    attempts.record(prepared, unit='u1', item='chat-only', kind='text', answer='聊天作答',
                    verdict='correct', checker='agent', via='chat')
    original = store.read_json

    def read(path, *args, **kwargs):
        assert not str(path).endswith('.keys.json')
        return original(path, *args, **kwargs)

    monkeypatch.setattr(store, 'read_json', read)
    with TestClient(viewer_http.create_app(prepared.study)) as client:
        response = client.get('/c/demo/api/attempts/u1')
        assert response.json()['items'] == {
            'q': {'answer': 'learner', 'verdict': 'partial', 'detail': '补充依据',
                  'at': paths.now_iso(), 'count': 1, 'reviewed': True, 'from_chat': False},
            'chat-only': {'answer': '聊天作答', 'verdict': 'correct', 'detail': None,
                          'at': paths.now_iso(), 'count': 0, 'reviewed': True, 'from_chat': True},
        }
        assert '123456789' not in response.text
        assert client.get('/c/demo/api/attempts/u2').json() == {'items': {}}
        assert client.get('/c/demo/api/attempts/missing').status_code == 404


def test_material_info_pdf_sizes_cached_and_label_refresh(prepared, monkeypatch):
    import pypdfium2 as pdfium
    index = prepared.index('demo-book')
    index['page_count'] = 3
    index['labels'] = [{'pdf': [1, 1], 'style': 'none'}, {'pdf': [2, 2], 'style': 'roman', 'start': 1},
                       {'pdf': [3, 3], 'style': 'arabic', 'start': 78}]
    store.write_json(prepared.index_json('demo-book'), index)
    source = prepared.study.root / index['pdf']
    with pdfium.PdfDocument.new() as document:
        for w, h in ((200, 300), (400, 250), (612, 792)):
            document.new_page(w, h).close()
        document.save(source)
    with TestClient(viewer_http.create_app(prepared.study)) as client:
        data = client.get('/api/materials/demo-book').json()
        assert data == {'sid': 'demo-book', 'title': '演示教材', 'short': 'Demo', 'page_count': 3,
                        'printed': [None, 'i', '78'], 'sizes': [[200, 300], [400, 250], [612, 792]]}
        cache = prepared.material_dir('demo-book') / 'sizes.json'
        assert store.read_json(cache) == data['sizes']
        def forbidden(*args, **kwargs):
            raise AssertionError('Cached requests must not reopen the PDF')
        monkeypatch.setattr(pdfium, 'PdfDocument', forbidden)
        assert client.get('/c/demo/api/materials/demo-book').json() == data
        index['labels'][-1]['start'] = 79
        store.write_json(prepared.index_json('demo-book'), index)
        assert client.get('/api/materials/demo-book').json()['printed'] == [None, 'i', '79']
        assert client.get('/api/materials/missing').status_code == 404


def test_large_material_reuses_disk_cache_across_apps(prepared, monkeypatch):
    import pypdfium2 as pdfium
    from study_harness import pages
    index = prepared.index('demo-book')
    index['page_count'] = 634
    index['labels'] = [{'pdf': [1, 634], 'style': 'arabic', 'start': 1}]
    store.write_json(prepared.index_json('demo-book'), index)
    store.atomic_write_bytes(prepared.study.root / index['pdf'], b'PDF stub')
    opened = []
    sizes_read = []

    class Page:
        def get_size(self):
            assert pages._PDFIUM_LOCK._is_owned()
            sizes_read.append(True)
            return (612, 792)

        def close(self):
            pass

    class Document:
        def __init__(self, source):
            assert pages._PDFIUM_LOCK._is_owned()
            opened.append(source)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def __getitem__(self, number):
            return Page()

    monkeypatch.setattr(pdfium, 'PdfDocument', Document)
    for _ in range(2):
        with TestClient(viewer_http.create_app(prepared.study)) as client:
            data = client.get('/api/materials/demo-book').json()
            assert len(data['sizes']) == len(data['printed']) == 634
    assert len(opened) == 1 and len(sizes_read) == 634


def test_scoped_static_assets_and_traversal(prepared, monkeypatch, tmp_path):
    dist = tmp_path / 'dist'
    monkeypatch.setattr(paths, 'VIEWER_DIST', dist)
    store.atomic_write_text(dist / 'index.html', '<h1>Reader</h1>')
    store.atomic_write_text(dist / 'assets/app.js', 'let ready = true;')
    store.atomic_write_text(tmp_path / 'secret.txt', 'SECRET')
    with TestClient(viewer_http.create_app(prepared.study)) as client:
        assert 'Reader' in client.get('/c/demo/').text
        assert 'ready' in client.get('/c/demo/assets/app.js').text
        assert client.get('/c/missing/assets/app.js').status_code == 404
        for endpoint in ('/c/demo/assets/%2e%2e/%2e%2e/secret.txt',
                         '/assets/..%5c..%5csecret.txt', '/c/demo/api/lesson/..%5csecret'):
            response = client.get(endpoint)
            assert response.status_code == 404 and 'SECRET' not in response.text


def test_sse_new_attempt_rows_and_seen_rewrite(prepared, monkeypatch):
    async def run():
        class Request:
            disconnected = False
            async def is_disconnected(self):
                return self.disconnected
        request = Request()
        attempts.record(prepared, unit='u1', item='q', kind='text', answer='before',
                        verdict='pending', checker='none', via='viewer')
        ticks = 0
        async def tick(delay):
            nonlocal ticks
            ticks += 1
            if ticks == 1:
                attempts.pending(prepared)
            elif ticks == 2:
                for unit in ('u2', 'u1', 'u2'):
                    attempts.record(prepared, unit=unit, item='q', kind='text', answer='new',
                                    verdict='correct', checker='agent', via='chat')
            else:
                request.disconnected = True
        monkeypatch.setattr(viewer_http.asyncio, 'sleep', tick)
        stream = viewer_http._events(request, prepared)
        event = await anext(stream)
        assert ticks == 2
        assert event == 'event: attempts\ndata: {"units": ["u2", "u1"]}\n\n'
        with pytest.raises(StopAsyncIteration):
            await anext(stream)
    asyncio.run(run())


def test_viewer_url_and_same_vault_health_reuse(prepared, monkeypatch):
    assert viewer_http.viewer_url(prepared) == f'http://127.0.0.1:{prepared.viewer_port()}/c/demo/'
    assert viewer_http.viewer_url(prepared, 'unit ?/中文').endswith('/c/demo/#/lesson/unit%20%3F%2F%E4%B8%AD%E6%96%87')
    assert viewer_http.viewer_lan_urls(prepared) == []
    monkeypatch.setattr(viewer_http, '_probe', lambda base: viewer_http._health(prepared.study))
    base = viewer_http.ensure_viewer(prepared.study)
    assert viewer_http.ensure_viewer(context.Course(prepared.study, 'other')) == base


def test_viewer_host_config_and_lan_urls(prepared, monkeypatch):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    meta = prepared.study.vault_config()
    meta['viewer'] = {'host': '0.0.0.0', 'port': port}
    store.write_yaml(prepared.study.vault_yaml, meta)
    assert prepared.viewer_host() == '0.0.0.0'
    monkeypatch.setattr(viewer_http, 'lan_ipv4_addresses', lambda: ['192.168.1.42', '100.64.0.9'])
    # Local viewer_url stays 127.0.0.1 when host is 0.0.0.0, while viewer_lan_urls lists LAN endpoints.
    assert viewer_http.viewer_url(prepared, 'u1') == f'http://127.0.0.1:{port}/c/demo/#/lesson/u1'
    assert viewer_http.viewer_lan_urls(prepared, 'u1') == [
        f'http://192.168.1.42:{port}/c/demo/#/lesson/u1',
        f'http://100.64.0.9:{port}/c/demo/#/lesson/u1',
    ]
    assert viewer_http.viewer_lan_urls(prepared.study) == [
        f'http://192.168.1.42:{port}/',
        f'http://100.64.0.9:{port}/',
    ]
    # Explicit specific IPv4 host uses that IP directly.
    meta['viewer'] = {'host': '192.168.1.42', 'port': port}
    store.write_yaml(prepared.study.vault_yaml, meta)
    assert viewer_http.viewer_url(prepared) == f'http://192.168.1.42:{port}/c/demo/'
    assert viewer_http.viewer_lan_urls(prepared) == [f'http://192.168.1.42:{port}/c/demo/']

    # Real bind on 0.0.0.0 and rebind when host changes.
    meta['viewer'] = {'host': '127.0.0.1', 'port': port}
    store.write_yaml(prepared.study.vault_yaml, meta)
    try:
        base_local = viewer_http.ensure_viewer(prepared)
        assert base_local == f'http://127.0.0.1:{port}'
        assert viewer_http._servers[port][2] == '127.0.0.1'
        base_lan = viewer_http.ensure_viewer(prepared, host='0.0.0.0')
        assert base_lan == f'http://127.0.0.1:{port}'
        assert viewer_http._servers[port][2] == '0.0.0.0'
        from urllib.request import ProxyHandler, build_opener
        with build_opener(ProxyHandler({})).open(base_lan + '/c/demo/api/course', timeout=3) as response:
            assert json.load(response)['course']['id'] == 'demo'
    finally:
        entry = viewer_http._servers.pop(port, None)
        if entry:
            entry[0].should_exit = True
            entry[1].join(timeout=3)
            assert not entry[1].is_alive()
