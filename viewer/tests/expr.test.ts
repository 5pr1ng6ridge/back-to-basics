import { describe, it, expect } from 'vitest';
import { compileExpr } from '../src/lib/expr';
import cases from '@schemas/widgets/figure-expr.cases.json';
type Env = Record<string, number>;
describe('figure expressions (shared cases with the server)', () => {
  for (const c of cases.values as { expr: string; env: Env; value: number | null }[]) {
    it(`${JSON.stringify(c.expr)} → ${c.value}`, () => {
      const v = compileExpr(c.expr, Object.keys(c.env))(c.env);
      if (c.value === null) expect(v).toBeNull();
      else expect(Math.abs((v as number) - c.value)).toBeLessThanOrEqual(1e-12 * Math.max(1, Math.abs(c.value)));
    });
  }
  for (const c of cases.errors as { expr: string; env: Env; error: string }[]) {
    it(`${JSON.stringify(c.expr)} fails with ${c.error}`, () => {
      expect(() => compileExpr(c.expr, Object.keys(c.env))).toThrow(c.error);
    });
  }
  it('passes numbers through and keeps env lookups live', () => {
    expect(compileExpr(2.5, [])({})).toBe(2.5);
    const f = compileExpr('a*x', ['a', 'x']);
    expect([f({ a: 2, x: 3 }), f({ a: -1, x: 3 })]).toEqual([6, -3]);
  });
});
