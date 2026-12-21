// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { useState } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { DeskShell } from '../src/components/ChatPanel';
import { MathKeysEditor } from '../src/components/MathKeysEditor';
import type { ChatSnapshot } from '../src/lib/chat';
import { DEFAULT_KEYS, keyDisplay, keyFromTyped, keyInsert, setCourseKeys, type MathKey } from '../src/lib/mathkeys';
import { AnswerInput } from '../src/widgets/MathInput';

const PROBABILITY: MathKey[] = [{ tex: '\\mathbb{E}[X]', insert: '\\mathbb{E}[#]', label: '期望' }, { tex: '\\binom{n}{k}', insert: '\\binom{#}{#}', label: '组合数' }, { tex: '\\sum' }];

describe('formula keys', () => {
  it('types the insert (or the TeX), shows slots as boxes, and reads typed keys', () => {
    expect(keyInsert({ tex: '\\sum' })).toBe('\\sum ');
    expect(keyInsert({ tex: 'x^{2}' })).toBe('x^{2}');
    expect(keyInsert(PROBABILITY[0])).toBe('\\mathbb{E}[#]');
    expect(keyDisplay({ tex: '\\frac{#}{#}' })).toBe('\\frac{\\square}{\\square}');
    expect(keyFromTyped(' $\\int_{#}^{#}$ ')).toEqual({ tex: '\\int_{\\square}^{\\square}', insert: '\\int_{#}^{#}' });
    expect(keyFromTyped('\\varepsilon')).toEqual({ tex: '\\varepsilon' });
    expect(keyFromTyped('  ')).toBeNull();
  });
});

function Answer() {
  const [text, setText] = useState('设 ');
  return <AnswerInput kind="text" text={text} setText={setText} selected={[]} setSelected={() => {}}/>;
}

describe('answer box', () => {
  afterEach(() => { cleanup(); setCourseKeys(null); });
  it('offers the course keys when the course has its own, the general set otherwise', () => {
    render(<Answer/>);
    expect(screen.getByRole('button', { name: '分式' })).toBeTruthy();
    act(() => setCourseKeys(PROBABILITY));
    expect(screen.queryByRole('button', { name: '分式' })).toBeNull();
    const box = screen.getByRole('textbox', { name: '你的答案' }) as HTMLTextAreaElement;
    box.setSelectionRange(2, 2);
    fireEvent.click(screen.getByRole('button', { name: '期望' }));
    expect(box.value).toBe('设 $\\mathbb{E}[]$');
    // The caret waits inside the brackets for the variable.
    expect(box.selectionStart).toBe('设 $\\mathbb{E}['.length);
    act(() => setCourseKeys(null));
    expect(screen.getByRole('button', { name: '分式' })).toBeTruthy();
  });
});

// ---- sidebar: Σ shows the same bar above the message box

class MockEventSource extends EventTarget {
  onopen: (() => void) | null = null; onerror: (() => void) | null = null; close = vi.fn();
  constructor(public url: string) { super(); }
}
const snapshot: ChatSnapshot = { epoch: 'e1', version: 1, full: true, busy: false, phase: 'idle', session_id: null, model: null, turns: 0, mode: 'auto', items: [] };
const json = (value: unknown, status = 200) => Promise.resolve(new Response(JSON.stringify(value), { status }));

describe('sidebar formula bar', () => {
  beforeEach(() => vi.stubGlobal('EventSource', MockEventSource));
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear(); setCourseKeys(null); });
  it('opens with Σ, remembers it, and types into the message', async () => {
    vi.stubGlobal('fetch', vi.fn((url: string) => url === '/api/chat' ? json({ ...snapshot, ready: true, root: '/vault' }) : json({ error: '未知' }, 404)));
    setCourseKeys(PROBABILITY);
    render(<DeskShell><p>页面</p></DeskShell>);
    fireEvent.click(screen.getByRole('button', { name: '打开 Claude 侧边栏' }));
    const box = await screen.findByRole('textbox', { name: '给 Claude 的消息' }) as HTMLTextAreaElement;
    await waitFor(() => expect(box.disabled).toBe(false));
    expect(screen.queryByRole('toolbar', { name: '公式快捷栏' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: '公式快捷栏' }));
    expect(localStorage.getItem('study-chat-math')).toBe('1');
    fireEvent.click(screen.getByRole('button', { name: '组合数' }));
    expect(box.value).toBe('$\\binom{}{}$');
    fireEvent.keyDown(box, { key: 'm', ctrlKey: true });
    expect(box.value).toContain('$$');
  });
});

// ---- settings: one course's keys

describe('settings editor', () => {
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
  it('starts from the general set, adds and removes keys, saves, and goes back to the general set', async () => {
    let stored: MathKey[] | null = null;
    const fetchMock = vi.fn((url: string, init?: RequestInit) => {
      if (url === '/c/prob/api/course') return json({ course: { id: 'prob', title: '概率论', materials: [], math_keys: stored }, units: [], bookmark: null });
      if (url === '/api/teaching/keys') { stored = JSON.parse(String(init?.body)).keys; return json({ course: 'prob', math_keys: stored }); }
      return json({ error: '未知' }, 404);
    });
    vi.stubGlobal('fetch', fetchMock);
    render(<MathKeysEditor course={{ id: 'prob', title: '概率论' }}/>);
    expect((await screen.findByText(/现在用通用快捷栏/)).textContent).toContain('概率论');
    expect(screen.getAllByRole('button', { name: /^移除/ }).length).toBe(DEFAULT_KEYS.length);
    const save = screen.getByRole('button', { name: '保存' }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: '移除 θ' }));
    fireEvent.change(screen.getByRole('textbox', { name: '新快捷键的 LaTeX' }), { target: { value: '\\mathbb{P}(#)' } });
    fireEvent.change(screen.getByRole('textbox', { name: '新快捷键的名称' }), { target: { value: '概率' } });
    fireEvent.click(screen.getByRole('button', { name: '添加' }));
    fireEvent.click(save);
    await screen.findByText(/已保存/);
    expect(stored!.length).toBe(DEFAULT_KEYS.length);
    expect(stored!.at(-1)).toEqual({ tex: '\\mathbb{P}(\\square)', insert: '\\mathbb{P}(#)', label: '概率' });
    expect(stored!.some(key => key.label === 'θ')).toBe(false);
    fireEvent.click(screen.getByRole('button', { name: '恢复通用' }));
    await screen.findByText('已恢复通用快捷栏');
    expect(stored).toBeNull();
  });
});
