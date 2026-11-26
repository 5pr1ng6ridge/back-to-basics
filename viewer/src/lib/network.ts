export interface MapNode {
  id: string;
  title: string;
  kind: string;
  domain: string;
  captured?: string;
  aliases: string[];
  summary: string;
}
export interface Edge {
  source: string;
  target: string;
  why: string;
}
export interface Network {
  nodes: MapNode[];
  edges: Edge[];
}
export interface Position {
  node: MapNode;
  col: number;
  row: number;
}
export const graphHref = (id: string, all = false) =>
  `/#/graph?${new URLSearchParams({ at: id, ...(all ? { view: 'all' } : {}) })}`;

// Columns measure steps from the chosen starting point. A backlink can also be followed.
export function exploreMap(data: Network, start: string, all: boolean) {
  const byId = new Map(data.nodes.map((n) => [n.id, n]));
  const adjacent = new Map(data.nodes.map((n) => [n.id, new Set<string>()]));
  for (const { source, target } of data.edges) {
    if (!byId.has(source) || !byId.has(target) || source === target) continue;
    adjacent.get(source)!.add(target);
    adjacent.get(target)!.add(source);
  }
  const positions = new Map<string, Position>();
  let base = 0;
  function component(first: string) {
    let layer = [first],
      depth = 0,
      height = 0;
    const seen = new Set([first]);
    while (layer.length && (all || depth <= 2)) {
      const next: string[] = [];
      layer.forEach((id, index) => {
        positions.set(id, { node: byId.get(id)!, col: depth, row: base + index });
        for (const dest of adjacent.get(id) ?? []) {
          if (!seen.has(dest)) {
            seen.add(dest);
            next.push(dest);
          }
        }
      });
      height = Math.max(height, layer.length);
      layer = next;
      depth++;
    }
    base += height + 1;
  }
  if (byId.has(start)) component(start);
  if (all) for (const n of data.nodes) if (!positions.has(n.id)) component(n.id);
  const first = adjacent.get(start) ?? new Set<string>();
  // A bridge with few neighbours is more specific than a broadly linked survey note.
  const specificity = (via: MapNode[]) =>
    via.reduce((score, n) => score + 1 / (adjacent.get(n.id)?.size || 1), 0);
  const suggestions = [...positions.values()]
    .filter((p) => p.col === 2)
    .map((p) => ({
      target: p.node,
      via: [...(adjacent.get(p.node.id) ?? [])].filter((id) => first.has(id)).map((id) => byId.get(id)!),
    }))
    .filter((s) => s.via.length)
    .sort(
      (a, b) =>
        specificity(b.via) - specificity(a.via) || a.target.title.localeCompare(b.target.title, 'zh'),
    );
  return { positions, suggestions };
}
