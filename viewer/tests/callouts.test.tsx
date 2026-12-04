// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, render } from '@testing-library/react';
import { Markdown } from '../src/components/Markdown';
import { headingId, splitDisplayMath } from '../src/lib/markdown';
import { SubmissionMeta } from '../src/widgets/Shared';

afterEach(cleanup);
const show = (text: string) => render(<Markdown text={text}/>).container;

describe('Obsidian callouts in lessons and notes', () => {
  it('renders a folded 拓展 box with a math title and a widget inside', () => {
    const root = show(['正文。', '', '> [!extend]- 拓展：为什么叫 $H(p)$', '> 熵的正文 $H=-\\sum p\\log_2 p$。', '>', '> ```widget:quiz', '> {"v":1,"id":"x1","prompt":"写一句","kind":"text"}', '> ```', '', '后文。'].join('\n'));
    const box = root.querySelector('details.callout') as HTMLDetailsElement;
    expect(box).toBeTruthy();
    expect(box.open).toBe(false);
    expect(box.className).toContain('callout-accent');
    const summary = box.querySelector('summary.callout-title')!;
    expect(summary.getAttribute('data-label')).toBe('拓展');
    expect(summary.textContent).toContain('拓展：为什么叫');
    expect(summary.querySelector('.katex')).toBeTruthy();
    expect(box.querySelector('p:not(.callout-title)')?.textContent).toContain('熵的正文');
    expect(box.querySelector('.widget-card')).toBeTruthy();
    expect(root.querySelector('blockquote')).toBeNull();
  });
  it('keeps open (+) and static callouts, labels untitled ones, leaves plain quotes alone', () => {
    const root = show('> [!note]+ 补充\n> 内容\n\n> [!warning]\n> 小心\n\n> 普通引文');
    const open = root.querySelector('details.callout') as HTMLDetailsElement;
    expect(open.open).toBe(true);
    const aside = root.querySelector('aside.callout')!;
    expect(aside.className).toContain('callout-warning');
    const title = aside.querySelector('.callout-title')!;
    expect(title.getAttribute('data-label')).toBe('注意');
    expect(title.hasAttribute('data-bare')).toBe(true);
    expect(aside.textContent).toContain('小心');
    expect(root.querySelector('blockquote')?.textContent).toContain('普通引文');
  });
  it('says when an answer shown under a question came from the chat', () => {
    const chat = render(<SubmissionMeta entry={{ count: 0, at: '2026-12-02T12:00:00Z', reviewed: true, from_chat: true }}/>).container;
    expect(chat.textContent).toContain('导师审阅 · 在对话里作答');
    cleanup();
    const viewer = render(<SubmissionMeta entry={{ count: 2, at: '2026-12-02T12:00:00Z', reviewed: false }}/>).container;
    expect(viewer.textContent).toContain('已提交 2 次');
  });
});

describe('display formulas written like in Obsidian', () => {
  const formula = ['$$\\begin{aligned}', 'a &= b \\\\', '&= c', '\\end{aligned}$$'];
  it('closes a multi-line formula whose $$ share its first and last line', () => {
    const root = show([...formula, '', '## 下一节', '', '```widget:quiz', '{"v":1,"id":"x1","prompt":"写一句","kind":"text"}', '```'].join('\n'));
    expect(root.querySelector('.katex-display')?.textContent).toContain('c');
    expect(root.querySelector('.katex-error')).toBeNull();
    expect(root.querySelector('h2')?.textContent).toBe('下一节');
    expect(root.querySelector('.widget-card')).toBeTruthy();
  });
  it('does the same in a callout and a list, and keeps text after the formula', () => {
    const root = show(['> [!extend]+ 拓展', ...formula.map(l => '> ' + l), '> 框内后文', '', '- $$\\begin{aligned}', '  x &= y', '  \\end{aligned}$$。', '', '后文'].join('\n'));
    expect(root.querySelectorAll('.katex-display')).toHaveLength(2);
    expect(root.querySelector('.callout')?.textContent).toContain('框内后文');
    expect(root.querySelector('li .katex-display')).toBeTruthy();
    expect(root.querySelector(':scope > p')?.textContent).toBe('后文');
  });
  it('leaves one-line formulas, code and unfinished formulas alone', () => {
    for (const text of ['$$a=b$$', '$$\na\n$$', '```\n$$x\ny$$\n```', '写到一半 \n$$\\begin{aligned}\na'])
      expect(splitDisplayMath(text)).toBe(text);
  });
});

it('finds a bookmarked heading that contains a formula', () => {
  const root = show('## 6 分解：$A=LU$ 与 `rref`');
  expect(root.querySelector('h2')?.id).toBe(headingId('6 分解：$A=LU$ 与 `rref`'));
});
