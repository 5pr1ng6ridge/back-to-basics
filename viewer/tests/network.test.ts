import { describe, expect, it } from 'vitest';
import { exploreMap, type Network } from '../src/lib/network';

describe('knowledge map', () => {
  it('finds two-step bridges through backlinks and keeps disconnected notes in the full map', () => {
    const data: Network = {
      nodes: ['fft', 'dft', 'inner', 'point', 'isolated'].map((id) => ({
        id,
        title: id,
        kind: 'concept',
        domain: '理学',
        aliases: [],
        summary: '',
      })),
      edges: [
        ['dft', 'fft'],
        ['fft', 'dft'],
        ['dft', 'inner'],
        ['inner', 'point'],
      ].map(([source, target]) => ({ source, target, why: '' })),
    };
    const near = exploreMap(data, 'fft', false);
    expect([...near.positions.keys()]).toEqual(['fft', 'dft', 'inner']);
    expect(near.suggestions.map((s) => [s.target.id, s.via.map((n) => n.id)])).toEqual([
      ['inner', ['dft']],
    ]);
    const full = exploreMap(data, 'fft', true);
    expect(full.positions.get('point')?.col).toBe(3);
    expect(full.positions.get('isolated')?.col).toBe(0);
    expect(exploreMap(data, 'isolated', true).suggestions).toEqual([]);
  });
});
