import { describe, expect, it } from 'vitest';
import { layoutNetwork, recommendations, type Network } from '../src/lib/network';
const data: Network = {
  courses: { algebra: '线性代数', calculus: '微积分学' },
  nodes: ['dot', 'inner', 'series', 'fourier', 'fragment', 'solo'].map((id, i) => ({
    id,
    title: id,
    kind: 'concept',
    domain: '数学',
    aliases: [],
    summary: '',
    courses: [['algebra'], ['algebra'], ['calculus'], ['algebra', 'calculus'], [], []][i],
    unitOrder: [0, 1, 0, 2, null, null][i],
    requires: [[], ['dot'], [], ['inner', 'series'], [], []][i],
  })),
  edges: [
    ['inner', 'dot'],
    ['fourier', 'inner'],
    ['fourier', 'series'],
    ['fragment', 'fourier'],
    ['fourier', 'fragment'],
  ].map(([source, target]) => ({ source, target, why: '' })),
};
describe('full-vault layout', () => {
  it('retains all components, orders actual prerequisites, and blends crossing lanes', () => {
    const map = layoutNetwork(data);
    expect(map.stars).toHaveLength(6);
    expect(map.edges).toHaveLength(4);
    for (const n of data.nodes)
      for (const p of n.requires ?? []) expect(map.byStar.get(p)!.x).toBeLessThan(map.byStar.get(n.id)!.x);
    expect(map.byStar.get('fourier')!.colors.length).toBeGreaterThan(1);
    expect(map.byStar.get('fragment')!.colors.length).toBeGreaterThan(1);
  });
  it('keeps the coordinates through searches, changing selection and API ordering', () => {
    const map = layoutNetwork(data);
    const coords = map.stars.map((s) => [s.node.id, s.x, s.y]);
    expect(recommendations(map, 'dot').map((r) => r.target.id)).toEqual(['fourier']);
    recommendations(map, 'fragment');
    expect(
      layoutNetwork({
        ...data,
        nodes: [...data.nodes].reverse(),
        edges: [...data.edges].reverse(),
      }).stars.map((s) => [s.node.id, s.x, s.y]),
    ).toEqual(coords);
  });
  it('terminates even when prerequisite notes form a cycle', () => {
    const nodes = data.nodes.map((n) => ({ ...n, requires: n.id === 'dot' ? ['inner'] : n.requires }));
    expect(layoutNetwork({ ...data, nodes }).stars.every((s) => Number.isFinite(s.x))).toBe(true);
  });
});
