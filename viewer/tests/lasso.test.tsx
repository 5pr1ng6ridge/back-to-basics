// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { DeskShell } from '../src/components/ChatPanel';
import { LassoLayer } from '../src/components/Lasso';
import type { ChatSnapshot } from '../src/lib/chat';
import * as lasso from '../src/lib/lasso';

vi.mock('../src/lib/lasso', async original => {
  const real = await original<typeof import('../src/lib/lasso')>();
  return { ...real, captureRegion: vi.fn(async (target: Element) => ({ id: 'cap1', dataUrl: 'data:image/png;base64,AAAA', mediaType: 'image/png' as const,
    label: real.describeTarget(target), width: 120, height: 80 })) };
});

const snip = (id: string, label = '原书 p.88'): lasso.Snip => ({ id, dataUrl: 'data:image/png;base64,iVBORw0KGgo=', mediaType: 'image/png', label, width: 10, height: 10 });

describe('lasso geometry', () => {
  it('crops the circled box to the target with a small margin, and drops tiny loops', () => {
    const loop = [{ x: 50, y: 60 }, { x: 150, y: 70 }, { x: 140, y: 160 }, { x: 60, y: 150 }];
    expect(lasso.bounds(loop)).toEqual({ left: 50, top: 60, width: 100, height: 100 });
    expect(lasso.cropBox(loop, { left: 0, top: 0, width: 400, height: 400 })).toEqual({ left: 40, top: 50, width: 120, height: 120 });
    // A loop that spills over the page edge keeps only the part on the page.
    expect(lasso.cropBox(loop, { left: 100, top: 100, width: 300, height: 300 })).toEqual({ left: 100, top: 100, width: 60, height: 70 });
    expect(lasso.cropBox([{ x: 5, y: 5 }, { x: 6, y: 6 }], { left: 0, top: 0, width: 400, height: 400 }, 0)).toBeNull();
  });
  it('keeps the source resolution but caps the long side, and thins the pointer trail', () => {
    expect(lasso.outputScale({ left: 0, top: 0, width: 200, height: 100 }, 2)).toBe(2);
    expect(lasso.outputScale({ left: 0, top: 0, width: 1000, height: 400 }, 3)).toBeCloseTo(1.6);
    expect(lasso.thin([{ x: 0, y: 0 }, { x: 1, y: 0 }, { x: 3, y: 0 }, { x: 3.5, y: 0 }, { x: 6, y: 0 }])).toEqual([{ x: 0, y: 0 }, { x: 3, y: 0 }, { x: 6, y: 0 }]);
  });
  it('says where the crop came from', () => {
    document.body.innerHTML = `<select class="material-select"><option selected>线性代数导论</option></select>
      <figure class="source-page"><figcaption>p.88 · PDF 108</figcaption><div><img id="page"></div></figure>
      <main><figure class="vector-figure"><div role="img" aria-label="偏置硬币的长度分布，p = 0.9"></div></figure><img id="note" alt="网格"></main>`;
    expect(lasso.describeTarget(document.getElementById('page')!)).toBe('原书《线性代数导论》 p.88 · PDF 108');
    expect(lasso.describeTarget(document.querySelector('.vector-figure')!)).toBe('讲义里的图「偏置硬币的长度分布」');
    expect(lasso.describeTarget(document.getElementById('note')!)).toBe('讲义里的图片「网格」');
    document.body.innerHTML = '';
  });
});

describe('drawing', () => {
  beforeEach(() => lasso.resetLassoForTests());
  afterEach(() => { cleanup(); lasso.resetLassoForTests(); document.body.className = ''; });

  it('marks what can be circled, cancels on Escape, and says so when the page has nothing to circle', () => {
    render(<><figure className="source-page"><figcaption>p.1</figcaption><img alt="p.1"/></figure><LassoLayer/></>);
    act(() => lasso.startLasso());
    expect(document.body.classList.contains('lassoing')).toBe(true);
    expect(screen.getByRole('status').textContent).toContain('圈出要问的部分');
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(lasso.lassoState().active).toBe(false);
    expect(document.body.classList.contains('lassoing')).toBe(false);
    cleanup();
    const opened = vi.fn(); window.addEventListener('desk:ask', opened);
    render(<LassoLayer/>);
    act(() => lasso.startLasso());
    expect(lasso.lassoState()).toMatchObject({ active: false, note: expect.stringContaining('没有能圈') });
    expect(opened).toHaveBeenCalledOnce(); window.removeEventListener('desk:ask', opened);
  });
  it('turns a loop drawn on a page into a picture and does not click what lies under it', async () => {
    const clicked = vi.fn();
    render(<><figure className="source-page"><figcaption>p.88 · PDF 108</figcaption><a href="#x" onClick={clicked}><img alt="p.88"/></a></figure><LassoLayer/></>);
    act(() => lasso.startLasso());
    const image = screen.getByAltText('p.88');
    fireEvent.pointerDown(image, { pointerId: 1, button: 0, clientX: 10, clientY: 10 });
    for (const [x, y] of [[60, 12], [64, 60], [12, 58], [11, 14]]) fireEvent.pointerMove(image, { pointerId: 1, clientX: x, clientY: y });
    expect(document.querySelector('.lasso-draw path')).toBeTruthy();
    fireEvent.pointerUp(image, { pointerId: 1, clientX: 11, clientY: 14 });
    fireEvent.click(image);
    await waitFor(() => expect(lasso.lassoState().snips).toHaveLength(1));
    expect(lasso.captureRegion).toHaveBeenCalledWith(image, expect.any(Array));
    expect(lasso.lassoState().snips[0].label).toContain('p.88');
    expect(lasso.lassoState().active).toBe(false);
    expect(clicked).not.toHaveBeenCalled();
  });
  it('asks for a real loop when the press was only a tap', () => {
    render(<><figure className="source-page"><img alt="p.2"/></figure><LassoLayer/></>);
    act(() => lasso.startLasso());
    const image = screen.getByAltText('p.2');
    fireEvent.pointerDown(image, { pointerId: 1, button: 0, clientX: 10, clientY: 10 });
    fireEvent.pointerUp(image, { pointerId: 1, clientX: 10, clientY: 10 });
    expect(screen.getByRole('status').textContent).toContain('绕着要问的部分画一圈');
    expect(lasso.lassoState().active).toBe(true);
  });
  it('holds at most four pictures', () => {
    for (const id of ['a', 'b', 'c', 'd', 'e']) lasso.addSnip(snip(id));
    expect(lasso.lassoState().snips.map(s => s.id)).toEqual(['a', 'b', 'c', 'd']);
    lasso.startLasso();
    expect(lasso.lassoState()).toMatchObject({ active: false, note: expect.stringContaining('最多附 4 张图') });
  });
});

// ---- the sidebar side: pictures in the box and in the transcript, and earlier conversations

class MockEventSource extends EventTarget {
  static instances: MockEventSource[] = [];
  onopen: (() => void) | null = null; onerror: (() => void) | null = null; close = vi.fn();
  constructor(public url: string) { super(); MockEventSource.instances.push(this); }
  emit(snapshot: Partial<ChatSnapshot>) { this.dispatchEvent(new MessageEvent('chat', { data: JSON.stringify({ ...base, ...snapshot }) })); }
}
const base: ChatSnapshot = { epoch: 'e1', version: 1, full: false, busy: false, phase: 'idle', session_id: null, model: null, turns: 0, mode: 'auto', items: [] };
const json = (value: unknown, status = 200) => Promise.resolve(new Response(JSON.stringify(value), { status }));
let fetchMock: ReturnType<typeof vi.fn>;
function serve(chat: unknown, extra: Record<string, (init?: RequestInit) => Promise<Response>> = {}) {
  fetchMock = vi.fn((url: string, init?: RequestInit) => {
    if (url === '/api/chat') return json(chat);
    if (extra[url]) return extra[url](init);
    if (init?.method === 'POST') return json({ ok: true, context: '书桌首页' });
    return json({ error: '未知' }, 404);
  });
  vi.stubGlobal('fetch', fetchMock);
}
const posts = (path: string) => fetchMock.mock.calls.filter(([url, init]) => url === path && (init as RequestInit | undefined)?.method === 'POST')
  .map(([, init]) => JSON.parse(String((init as RequestInit).body)));

describe('sidebar pictures and history', () => {
  beforeEach(() => { MockEventSource.instances = []; vi.stubGlobal('EventSource', MockEventSource); lasso.resetLassoForTests(); });
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear(); lasso.resetLassoForTests(); });

  it('sends circled pictures, even without words, and shows them in the conversation', async () => {
    serve({ ...base, full: true, ready: true, root: '/vault' });
    render(<DeskShell><p>页面</p></DeskShell>);
    fireEvent.click(screen.getByRole('button', { name: '打开 Claude 侧边栏' }));
    const box = await screen.findByRole('textbox', { name: '给 Claude 的消息' });
    await waitFor(() => expect((box as HTMLTextAreaElement).disabled).toBe(false));
    expect((screen.getByRole('button', { name: '发送' }) as HTMLButtonElement).disabled).toBe(true);
    act(() => { lasso.addSnip(snip('a', '原书 p.88 · PDF 108')); lasso.addSnip(snip('b', '讲义里的图')); });
    expect(screen.getByAltText('原书 p.88 · PDF 108')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: '不发送这张图：讲义里的图' }));
    expect(screen.queryByAltText('讲义里的图')).toBeNull();
    expect((box as HTMLTextAreaElement).placeholder).toContain('不写也行');
    fireEvent.click(screen.getByRole('button', { name: '发送' }));
    await waitFor(() => expect(posts('/api/chat/send')).toHaveLength(1));
    expect(posts('/api/chat/send')[0]).toEqual({ text: '', context: { page: 'home' },
      images: [{ data: 'data:image/png;base64,iVBORw0KGgo=', media_type: 'image/png', label: '原书 p.88 · PDF 108' }] });
    await waitFor(() => expect(lasso.lassoState().snips).toHaveLength(0));
    act(() => MockEventSource.instances[0].emit({ version: 2, items: [{ id: 'u1', v: 2, kind: 'user', text: '', images: [{ id: '0123456789abcdef.png', label: '原书 p.88' }] }] }));
    const shown = screen.getByAltText('原书 p.88') as HTMLImageElement;
    expect(shown.getAttribute('src')).toBe('/api/chat/image/0123456789abcdef.png');
    expect(shown.closest('.chat-user')?.querySelector('p')).toBeNull();
  });
  it('starts drawing from the sidebar and gets out of the way on a narrow screen', async () => {
    serve({ ...base, full: true, ready: true, root: '/vault' });
    render(<DeskShell><main><figure className="vector-figure"><div role="img" aria-label="图"/></figure></main></DeskShell>);
    fireEvent.click(screen.getByRole('button', { name: '打开 Claude 侧边栏' }));
    await waitFor(() => expect((screen.getByRole('button', { name: '圈一块发给 Claude' }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole('button', { name: '圈一块发给 Claude' }));
    expect(lasso.lassoState().active).toBe(true);
    // jsdom matches no media query, so this is the narrow layout: the slide-over closes while the learner draws.
    expect(screen.queryByRole('dialog', { name: 'Claude' })).toBeNull();
    act(() => { lasso.addSnip(snip('a', '讲义里的图')); lasso.openSidebar(); });
    expect(await screen.findByAltText('讲义里的图')).toBeTruthy();
  });
  it('lists earlier conversations and switches to one', async () => {
    const sessions = [
      { id: 's-now', title: '我们刚才讲了哪一站', updated: '2026-12-15T03:00:00-08:00', started: null, prompts: 4, entrypoint: 'sdk-cli', desk: true, current: true },
      { id: 's-old', title: '重置噪声那条支线', updated: '2026-12-03T08:50:00-08:00', started: null, prompts: 12, entrypoint: 'sdk-cli', desk: true, current: false },
      { id: 's-term', title: '在终端里问的', updated: '2026-11-26T07:51:00-08:00', started: null, prompts: 2, entrypoint: 'cli', desk: false, current: false },
    ];
    serve({ ...base, full: true, ready: true, root: '/vault', session_id: 's-now' }, { '/api/chat/sessions': () => json({ sessions, current: 's-now' }) });
    render(<DeskShell><p>页面</p></DeskShell>);
    fireEvent.click(screen.getByRole('button', { name: '打开 Claude 侧边栏' }));
    await screen.findByRole('textbox', { name: '给 Claude 的消息' });
    fireEvent.click(screen.getByRole('button', { name: '更多' }));
    fireEvent.click(screen.getByRole('menuitemcheckbox', { name: '历史对话' }));
    const old = (await screen.findByText('重置噪声那条支线')).closest('button')!;
    expect(screen.getByText('我们刚才讲了哪一站').closest('button')?.getAttribute('aria-current')).toBe('true');
    expect(screen.getByText('在终端里问的').closest('button')?.textContent).toContain('终端');
    fireEvent.click(screen.getByText('我们刚才讲了哪一站'));
    fireEvent.click(old);
    await waitFor(() => expect(posts('/api/chat/switch')).toEqual([{ id: 's-old' }]));
    await waitFor(() => expect(screen.queryByRole('region', { name: '历史对话' })).toBeNull());
    act(() => MockEventSource.instances[0].emit({ epoch: 'e2', full: true, version: 3, session_id: 's-old', items: [{ id: 'h1', v: 1, kind: 'user', text: '把讲义都删掉' }] }));
    expect(screen.getByText('把讲义都删掉')).toBeTruthy();
  });
  it('starts a new conversation at once, since the old one stays in the history', async () => {
    serve({ ...base, full: true, ready: true, root: '/vault', session_id: 's-now', items: [{ id: 'u1', v: 1, kind: 'user', text: '你好' }] });
    render(<DeskShell><p>页面</p></DeskShell>);
    fireEvent.click(screen.getByRole('button', { name: '打开 Claude 侧边栏' }));
    await screen.findByText('你好');
    fireEvent.click(screen.getByRole('button', { name: '新对话' }));
    await waitFor(() => expect(posts('/api/chat/new')).toHaveLength(1));
  });
});
