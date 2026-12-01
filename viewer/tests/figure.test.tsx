// @vitest-environment jsdom
import { afterEach, describe, it, expect } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { compileFigure, envOf, initialState, niceStep, sampleCurve, type Shape } from '../src/lib/figure';
import type { Figure } from '../src/lib/types';
import { Widget } from '../src/widgets/Widget';
import { parseWidget } from '../src/lib/widgets';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

// jsdom has no ResizeObserver; Mafs only needs it to measure its width.
globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as unknown as typeof ResizeObserver;
const base: Figure = { v: 1, id: 'f', x: [-4, 4], y: [-2, 6], items: [] };
const shapesOf = (fig: Figure) => { const s = initialState(fig); return compileFigure(fig).shapes(envOf(s.params, s.points)); };

describe('widget:figure geometry', () => {
  it('picks 1–2–5 grid steps', () => {
    expect([niceStep(8), niceStep(20), niceStep(1), niceStep(100), niceStep(6.28)]).toEqual([1, 2, 0.1, 10, 1]);
  });
  it('breaks curves at undefined values and asymptotes', () => {
    const view = { x: [-4, 4] as [number, number], y: [-2, 6] as [number, number] };
    expect(sampleCurve(x => [x, x * x], [-1, 1], 10, view)).toHaveLength(1);
    expect(sampleCurve(x => (x < 0 ? null : [x, Math.sqrt(x)]), [-1, 1], 10, view)).toHaveLength(1);
    expect(sampleCurve(x => [x, 1 / x], [-1, 1], 11, view).length).toBe(2);
    expect(sampleCurve(x => [x, Math.tan(x)], [-4, 4], 400, view).length).toBeGreaterThanOrEqual(3);
  });
  it('follows sliders and draggable points', () => {
    const fig: Figure = { ...base, params: [{ name: 'a', min: 0, max: 2, value: 1 }],
      items: [{ type: 'point', id: 'P', at: [1, 2], movable: true }, { type: 'segment', from: [0, 0], to: ['P.x', 'a*P.y'] },
        { type: 'circle', center: [0, 0], r: 'sqrt(P.x^2+P.y^2)' }],
      readouts: [{ label: 'r', value: 'sqrt(P.x^2+P.y^2)', digits: 2 }] };
    const f = compileFigure(fig);
    const at = (a: number, P: [number, number]) => f.shapes(envOf({ a }, { P }));
    expect(at(1, [1, 2])[1]).toMatchObject({ kind: 'segment', to: [1, 2] });
    expect(at(2, [3, 4])[1]).toMatchObject({ kind: 'segment', to: [3, 8] });
    expect(at(1, [3, 4])[2]).toMatchObject({ kind: 'circle', r: 5 });
    expect(f.readouts(envOf({ a: 1 }, { P: [1, 1] }))).toEqual([{ label: 'r', text: '1.41' }]);
  });
  it('draws every item type with default colours', () => {
    const shapes = shapesOf({ ...base, items: [
      { type: 'function', y: 'x^2', label: 'f' }, { type: 'parametric', x: 'cos(t)', y: 'sin(t)', t: [0, '2*pi'] },
      { type: 'area', top: 'x^2', x: [0, 1] }, { type: 'bars', data: [[1, 2], [2, 3]] }, { type: 'point', at: [1, 1] },
      { type: 'vector', to: [2, 1] }, { type: 'segment', from: [0, 0], to: [1, 1] }, { type: 'line', through: [[0, 0], [1, 1]] },
      { type: 'circle', center: [0, 0], r: 1 }, { type: 'polygon', points: [[0, 0], [1, 0], [0, 1]] }, { type: 'text', at: [0, 0], tex: 'O' }] });
    expect(shapes.map(s => s.kind)).toEqual(['path', 'path', 'path', 'path', 'point', 'vector', 'segment', 'line', 'circle', 'polygon', 'text']);
    expect(shapes.map(s => s.color)).toEqual(['blue', 'blue', 'blue', 'blue', 'ink', 'blue', 'ink', 'ink', 'blue', 'blue', 'ink']);
    expect((shapes[0] as Extract<Shape, { kind: 'path' }>).label?.tex).toBe('f');
  });
  it('names the item when an expression is wrong', () => {
    expect(() => compileFigure({ ...base, items: [{ type: 'point', at: [0, 0] }, { type: 'function', y: 'q*x' }] })).toThrow('items[1]（function）的 y：未知名称 q');
    expect(() => compileFigure({ ...base, items: [{ type: 'point', at: [0, 0], movable: true }] })).toThrow('可拖动的点要有 id');
  });
  afterEach(cleanup);
  it('renders in a lesson, moves with its slider, resets, and reports bad figures in place', () => {
    const fig = { ...base, title: '抛物线', params: [{ name: 'a', min: 0, max: 2, step: 0.5, value: 1 }], items: [{ type: 'function', y: 'a*x^2' }],
      readouts: [{ label: 'f(1)', value: 'a' }] };
    render(<Widget type="figure" source={JSON.stringify(fig)}/>);
    expect(screen.getByText('抛物线')).toBeTruthy();
    const reset = screen.getByRole('button', { name: '复原' }) as HTMLButtonElement;
    expect(reset.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText('滑块 a'), { target: { value: '1.5' } });
    expect(document.querySelector('.figure-readouts output')?.textContent).toBe('1.5');
    expect(reset.disabled).toBe(false);
    fireEvent.click(reset);
    expect(document.querySelector('.figure-readouts output')?.textContent).toBe('1');
    cleanup();
    render(<Widget type="figure" source={JSON.stringify({ ...base, items: [{ type: 'function', y: '2x' }] })}/>);
    expect(screen.getByRole('alert').textContent).toContain('乘号不能省略');
  });
  it('accepts the figure examples in the teaching guide', () => {
    const guide = readFileSync(resolve(process.cwd(), '../skills/teach/references/lesson-format.md'), 'utf8');
    const examples = [...guide.matchAll(/```widget:figure\n([\s\S]*?)\n```/g)].map(m => m[1]);
    expect(examples.length).toBeGreaterThan(0);
    for (const source of examples) expect(compileFigure(parseWidget('figure', source)).shapes({ a: 1, b: 1 }).length).toBeGreaterThan(0);
  });
});
