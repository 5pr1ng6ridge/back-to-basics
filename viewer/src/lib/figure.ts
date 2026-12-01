// widget:figure → plain geometry for a given slider/point state. The component only maps geometry to SVG,
// so everything that depends on the figure's JSON is testable here.
import { compileExpr, type Env } from './expr';
import type { FigColor, FigExpr, FigPair, Figure, FigureItem } from './types';

export type Pt = [number, number];
export type Label = { at: Pt; tex: string };
export type Shape =
  | { kind: 'path'; d: string; color: FigColor; dashed: boolean; fill: number; stroke: boolean; label?: Label }
  | { kind: 'point'; at: Pt; color: FigColor; label?: Label }
  | { kind: 'movable'; id: string; color: FigColor; label?: string }
  | { kind: 'vector'; from: Pt; to: Pt; color: FigColor; dashed: boolean; label?: Label }
  | { kind: 'segment'; from: Pt; to: Pt; color: FigColor; dashed: boolean; label?: Label }
  | { kind: 'line'; through: [Pt, Pt]; color: FigColor; dashed: boolean; label?: Label }
  | { kind: 'circle'; center: Pt; r: number; color: FigColor; dashed: boolean; fill: boolean; label?: Label }
  | { kind: 'polygon'; points: Pt[]; color: FigColor; dashed: boolean; fill: boolean; label?: Label }
  | { kind: 'text'; at: Pt; tex: string; color: FigColor };

/** Default colour per item type; the static SVG export uses the same table. */
export const DEFAULT_COLOR: Record<FigureItem['type'], FigColor> = {
  function: 'blue', parametric: 'blue', area: 'blue', bars: 'blue', vector: 'blue', circle: 'blue', polygon: 'blue',
  point: 'ink', segment: 'ink', line: 'ink', text: 'ink',
};

/** A 1–2–5 grid step giving about 8 lines across `span`. */
export function niceStep(span: number, target = 8): number {
  if (!(span > 0)) return 1;
  const base = 10 ** Math.floor(Math.log10(span / target));
  const options = [1, 2, 5, 10].map(m => m * base);
  return options.reduce((best, step) => (Math.abs(span / step - target) < Math.abs(span / best - target) ? step : best));
}

/** Initial state: slider values and movable point positions. */
export function initialState(fig: Figure): { params: Record<string, number>; points: Record<string, Pt> } {
  const params = Object.fromEntries((fig.params ?? []).map(p => [p.name, p.value]));
  const points: Record<string, Pt> = {};
  for (const item of fig.items) if (item.type === 'point' && item.movable && item.id) points[item.id] = [Number(item.at[0]), Number(item.at[1])];
  return { params, points };
}

export function envOf(params: Record<string, number>, points: Record<string, Pt>): Env {
  const env: Record<string, number> = { ...params };
  for (const [id, [x, y]] of Object.entries(points)) { env[`${id}.x`] = x; env[`${id}.y`] = y; }
  return env;
}

/** Break a sampled curve at undefined values and at jumps taller than twice the visible height (asymptotes). */
export function sampleCurve(at: (s: number) => Pt | null, [a, b]: Pt, n: number, view: { x: Pt; y: Pt }): Pt[][] {
  const xSpan = view.x[1] - view.x[0], ySpan = view.y[1] - view.y[0];
  const clamp = (v: number, [lo, hi]: Pt, span: number) => Math.min(hi + 10 * span, Math.max(lo - 10 * span, v));
  const runs: Pt[][] = [];
  let run: Pt[] = [], prev: Pt | null = null;
  for (let i = 0; i <= n; i++) {
    const p = at(a + ((b - a) * i) / n);
    if (!p) { prev = null; if (run.length) runs.push(run); run = []; continue; }
    if (prev && Math.abs(p[1] - prev[1]) > 2 * ySpan) { runs.push(run); run = []; }
    prev = p;
    run.push([clamp(p[0], view.x, xSpan), clamp(p[1], view.y, ySpan)]);
  }
  if (run.length) runs.push(run);
  return runs.filter(r => r.length > 1);
}

const fmt = (n: number) => String(Math.round(n * 1e6) / 1e6);
export const pathOf = (runs: Pt[][], close = false) => runs.map(r => `M ${r.map(p => `${fmt(p[0])} ${fmt(p[1])}`).join(' L ')}${close ? ' Z' : ''}`).join(' ');

/** Compile a figure once; the result maps a state to shapes. Throws an Error naming the item on a bad expression. */
export function compileFigure(fig: Figure) {
  const movable = fig.items.flatMap(item => (item.type === 'point' && item.movable ? [item.id ?? ''] : []));
  if (movable.includes('')) throw new Error('可拖动的点要有 id');
  const names = [...(fig.params ?? []).map(p => p.name), ...movable.flatMap(id => [`${id}.x`, `${id}.y`])];
  // The visible area can be wider than x/y when the axes keep equal units; sample a margin around it.
  const view = { x: fig.x as Pt, y: fig.y as Pt };
  const xSpan = fig.x[1] - fig.x[0], ySpan = fig.y[1] - fig.y[0];
  const reach: Pt = fig.equal ? [fig.x[0] - xSpan, fig.x[1] + xSpan] : view.x;
  const where = (i: number, field: string) => `items[${i}]（${fig.items[i].type}）的 ${field}`;
  function ex(src: FigExpr, at: string, extra: string[] = []) {
    try { return compileExpr(src, [...names, ...extra]); } catch (error) { throw new Error(`${at}：${(error as Error).message}`); }
  }
  const pair = (p: FigPair, at: string) => { const [fx, fy] = [ex(p[0], at), ex(p[1], at)]; return (env: Env): Pt | null => { const x = fx(env), y = fy(env); return x === null || y === null ? null : [x, y]; }; };
  const near = (p: Pt): Pt => [p[0] + 0.03 * xSpan, p[1] + 0.06 * ySpan];

  const parts = fig.items.map((item, i): ((env: Env) => Shape | null) => {
    const color = item.color ?? DEFAULT_COLOR[item.type];
    const dashed = 'style' in item && item.style === 'dashed';
    const label = 'label' in item ? item.label : undefined;
    switch (item.type) {
      case 'function': {
        const f = ex(item.y, where(i, 'y'), ['x']);
        const dom = item.domain ? pair(item.domain, where(i, 'domain')) : null;
        const labelAt = item.labelAt !== undefined ? ex(item.labelAt, where(i, 'labelAt')) : null;
        return env => {
          const d = dom ? dom(env) : reach;
          if (!d) return null;
          const span: Pt = [Math.max(d[0], reach[0]), Math.min(d[1], reach[1])];
          if (!(span[0] < span[1])) return null;
          const y = (x: number) => f({ ...env, x });
          const runs = sampleCurve(x => { const v = y(x); return v === null ? null : [x, v]; }, span, fig.equal ? 1200 : 600, view);
          let tag: Label | undefined;
          if (label) {
            const lx = labelAt ? labelAt(env) : Math.min(span[1], view.x[1]) - 0.08 * xSpan;
            const ly = lx === null ? null : y(lx);
            if (lx !== null && ly !== null) tag = { at: [lx, ly + 0.07 * ySpan], tex: label };
          }
          return { kind: 'path', d: pathOf(runs), color, dashed, fill: 0, stroke: true, label: tag };
        };
      }
      case 'parametric': {
        const fx = ex(item.x, where(i, 'x'), ['t']), fy = ex(item.y, where(i, 'y'), ['t']);
        const range = pair(item.t, where(i, 't'));
        return env => {
          const t = range(env);
          if (!t) return null;
          const at = (s: number): Pt | null => { const x = fx({ ...env, t: s }), y = fy({ ...env, t: s }); return x === null || y === null ? null : [x, y]; };
          const runs = sampleCurve(at, t, 600, view);
          const end = runs.at(-1)?.at(-1);
          return { kind: 'path', d: pathOf(runs), color, dashed, fill: 0, stroke: true, label: label && end ? { at: near(end), tex: label } : undefined };
        };
      }
      case 'area': {
        const top = ex(item.top, where(i, 'top'), ['x']), bottom = ex(item.bottom ?? '0', where(i, 'bottom'), ['x']);
        const range = pair(item.x, where(i, 'x'));
        return env => {
          const r = range(env);
          if (!r || !(r[0] < r[1])) return null;
          const runs: Pt[][] = [];
          let up: Pt[] = [], down: Pt[] = [];
          const flush = () => { if (up.length > 1) runs.push([...up, ...down.reverse()]); up = []; down = []; };
          for (let k = 0; k <= 240; k++) {
            const x = r[0] + ((r[1] - r[0]) * k) / 240, t = top({ ...env, x }), b = bottom({ ...env, x });
            if (t === null || b === null) { flush(); continue; }
            up.push([x, t]); down.push([x, b]);
          }
          flush();
          const mid = (r[0] + r[1]) / 2, t = top({ ...env, x: mid }), b = bottom({ ...env, x: mid });
          return { kind: 'path', d: pathOf(runs, true), color, dashed: false, fill: 0.18, stroke: false,
            label: label && t !== null && b !== null ? { at: [mid, (t + b) / 2], tex: label } : undefined };
        };
      }
      case 'bars': {
        const bars = item.data.map((p, k) => pair(p, `${where(i, 'data')}[${k}]`));
        const w = (item.width ?? 0.8) / 2;
        return env => {
          const rects = bars.map(b => b(env)).filter((b): b is Pt => b !== null);
          const runs = rects.map(([x, h]): Pt[] => [[x - w, 0], [x + w, 0], [x + w, h], [x - w, h]]);
          const top = rects.reduce<Pt | null>((best, b) => (!best || b[1] > best[1] ? b : best), null);
          return { kind: 'path', d: pathOf(runs, true), color, dashed: false, fill: 0.55, stroke: true,
            label: label && top ? { at: [top[0], top[1] + 0.07 * ySpan], tex: label } : undefined };
        };
      }
      case 'point': {
        if (item.movable) return () => ({ kind: 'movable', id: item.id!, color, label });
        const at = pair(item.at, where(i, 'at'));
        return env => { const p = at(env); return p && { kind: 'point', at: p, color, label: label ? { at: near(p), tex: label } : undefined }; };
      }
      case 'vector': case 'segment': {
        const from = item.type === 'vector' && !item.from ? () => [0, 0] as Pt : pair(item.from!, where(i, 'from'));
        const to = pair(item.to, where(i, 'to'));
        return env => {
          const a = from(env), b = to(env);
          if (!a || !b) return null;
          const tag = label ? { at: item.type === 'vector' ? near(b) : near([(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]), tex: label } : undefined;
          return { kind: item.type, from: a, to: b, color, dashed, label: tag };
        };
      }
      case 'line': {
        const [p, q] = item.through.map((t, k) => pair(t, `${where(i, 'through')}[${k}]`));
        return env => { const a = p(env), b = q(env); return a && b ? { kind: 'line', through: [a, b], color, dashed, label: label ? { at: near(b), tex: label } : undefined } : null; };
      }
      case 'circle': {
        const center = pair(item.center, where(i, 'center')), r = ex(item.r, where(i, 'r'));
        return env => {
          const c = center(env), radius = r(env);
          if (!c || radius === null || radius < 0) return null;
          const tag = label ? { at: [c[0] + radius * 0.75, c[1] + radius * 0.75] as Pt, tex: label } : undefined;
          return { kind: 'circle', center: c, r: radius, color, dashed, fill: !!item.fill, label: tag };
        };
      }
      case 'polygon': {
        const points = item.points.map((p, k) => pair(p, `${where(i, 'points')}[${k}]`));
        return env => {
          const ps = points.map(p => p(env));
          if (ps.some(p => !p)) return null;
          const all = ps as Pt[];
          const c: Pt = [all.reduce((s, p) => s + p[0], 0) / all.length, all.reduce((s, p) => s + p[1], 0) / all.length];
          return { kind: 'polygon', points: all, color, dashed, fill: item.fill ?? true, label: label ? { at: c, tex: label } : undefined };
        };
      }
      case 'text': {
        const at = pair(item.at, where(i, 'at'));
        return env => { const p = at(env); return p && { kind: 'text', at: p, tex: item.tex, color }; };
      }
    }
  });
  // Keep item labels inside the plot so a label at the edge of the range is not cut off.
  const inside = ([x, y]: Pt): Pt => [Math.min(fig.x[1] - 0.04 * xSpan, Math.max(fig.x[0] + 0.04 * xSpan, x)),
    Math.min(fig.y[1] - 0.05 * ySpan, Math.max(fig.y[0] + 0.05 * ySpan, y))];
  const placed = (s: Shape): Shape => ('label' in s && s.label && typeof s.label === 'object' ? { ...s, label: { ...s.label, at: inside(s.label.at) } } as Shape : s);
  const readouts = (fig.readouts ?? []).map((r, k) => ({ label: r.label, digits: r.digits ?? 3, value: ex(r.value, `readouts[${k}]`) }));
  return {
    shapes: (env: Env) => parts.map(p => p(env)).filter((s): s is Shape => s !== null).map(placed),
    readouts: (env: Env) => readouts.map(r => { const v = r.value(env); return { label: r.label, text: v === null ? '—' : String(Number(v.toFixed(r.digits))) }; }),
  };
}
