export interface MapNode {
  id: string;
  title: string;
  kind: string;
  domain: string;
  aliases: string[];
  summary: string;
  courses?: string[];
  unitOrder?: number | null;
  requires?: string[];
}
export interface Edge {
  source: string;
  target: string;
  why: string;
}
export interface Network {
  nodes: MapNode[];
  edges: Edge[];
  courses?: Record<string, string>;
}
export const graphHref = (id: string) => `/#/graph?${new URLSearchParams({ at: id })}`;

const palette = ['#78bbff', '#67dfc0', '#e6b6ff', '#ffb781', '#e9db86', '#fa9dbc', '#86dbe8'];
function offset(id: string) {
  let hash = 2166136261;
  for (const char of id) hash = Math.imul(hash ^ char.charCodeAt(0), 16777619);
  return (hash >>> 0) / 4294967296;
}
export function layoutNetwork(data: Network) {
  const nodes = [...data.nodes].sort((a, b) => a.id.localeCompare(b.id));
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const adjacent = new Map(nodes.map((n) => [n.id, new Set<string>()]));
  const edges: Edge[] = [];
  for (const e of data.edges) {
    const friends = adjacent.get(e.source);
    if (!friends || !byId.has(e.target) || e.source === e.target || friends.has(e.target)) continue;
    friends.add(e.target);
    adjacent.get(e.target)!.add(e.source);
    edges.push(e);
  }
  for (const [id, neighbours] of adjacent) adjacent.set(id, new Set([...neighbours].sort()));
  const memberships = (n: MapNode) =>
    n.courses?.length ? [...n.courses].sort().map((c) => 'course:' + c) : ['domain:' + n.domain];
  const keys = [...new Set(nodes.flatMap(memberships))].sort();
  const tracks = keys.map((key, i) => ({
    key,
    label: key.startsWith('course:') ? (data.courses?.[key.slice(7)] ?? key.slice(7)) : key.slice(7),
    color: palette[i % palette.length],
  }));
  const trackByKey = new Map(tracks.map((t, i) => [t.key, { ...t, i }]));
  // Use syllabus anchors first; ordinary references only suggest a neighbourhood for unplaced notes.
  const known = nodes.flatMap((n) => (n.unitOrder == null ? [] : [n.unitOrder]));
  const anchors = [...new Set(known)].sort((a, b) => a - b);
  const depth = new Map<string, number>();
  function initial(n: MapNode) {
    if (n.unitOrder != null) return anchors.indexOf(n.unitOrder);
    const neighbours = [...adjacent.get(n.id)!]
      .map((id) => byId.get(id)!.unitOrder)
      .filter((v): v is number => v != null);
    return neighbours.length
      ? neighbours.reduce((s, u) => s + anchors.indexOf(u), 0) / neighbours.length + 0.35
      : Math.max(1, anchors.length / 2);
  }
  // Ignore back edges in inconsistent prerequisite cycles. Unrelated references impose no ordering.
  const active = new Set<string>();
  function rank(n: MapNode): number {
    if (depth.has(n.id)) return depth.get(n.id)!;
    active.add(n.id);
    let level = initial(n);
    for (const id of [...(n.requires ?? [])].sort()) {
      const prerequisite = byId.get(id);
      if (prerequisite && !active.has(id)) level = Math.max(level, rank(prerequisite) + 1);
    }
    active.delete(n.id);
    depth.set(n.id, level);
    return level;
  }
  nodes.forEach(rank);
  const maxLevel = Math.max(1, ...depth.values());
  const span = Math.max(830, Math.min(maxLevel * 110, Math.max(1000, nodes.length * 28)));
  const pitch = Math.max(100, Math.min(255, 48 + Math.sqrt(nodes.length) * 20));
  const stars = nodes.map((node) => {
    const own = memberships(node),
      friends = adjacent.get(node.id)!;
    const weights = new Map<string, number>();
    const add = (key: string, w: number) => weights.set(key, (weights.get(key) ?? 0) + w);
    own.forEach((key) => add(key, 1 / own.length));
    for (const id of friends) {
      const other = memberships(byId.get(id)!);
      other.forEach((key) => add(key, 0.72 / (friends.size * other.length)));
    }
    const weighted = [...weights].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
    const sum = weighted.reduce((s, [, w]) => s + w, 0);
    const lane = weighted.reduce((s, [key, w]) => s + trackByKey.get(key)!.i * w, 0) / sum;
    const colors = weighted.map(([key, w]) => ({
      color: trackByKey.get(key)!.color,
      weight: w / sum,
      key,
    }));
    const jitter = Math.min(38, (span / maxLevel) * 0.55);
    const x = 55 + (span * depth.get(node.id)!) / maxLevel + (offset(node.id + 'x') - 0.5) * jitter;
    const y = 60 + pitch * lane + (offset(node.id + 'y') - 0.5) * 60;
    return { node, x, y, colors, own };
  });
  // Keep the small labels clear without snapping the actual stars to rows or columns.
  const placed: typeof stars = [];
  for (const star of [...stars].sort((a, b) => a.y - b.y || a.x - b.x)) {
    const width = (s: typeof star) => Math.min(14, [...s.node.title].length) * 13 + 20;
    let y = star.y;
    for (const other of placed) {
      if (star.x < other.x + width(other) && other.x < star.x + width(star) && Math.abs(y - other.y) < 25)
        y = other.y + 25;
    }
    star.y = y;
    placed.push(star);
    placed.sort((a, b) => a.y - b.y);
  }
  return {
    stars,
    tracks,
    edges,
    adjacent,
    byId,
    byStar: new Map(stars.map((s) => [s.node.id, s])),
    width: span + 280,
    height: Math.max(220, ...stars.map((s) => s.y + 50)),
  };
}
export type StarMap = ReturnType<typeof layoutNetwork>;
export function recommendations(map: StarMap, start: string) {
  const first = map.adjacent.get(start) ?? new Set<string>();
  const paths = new Map<string, string[]>();
  for (const via of first)
    for (const dest of map.adjacent.get(via) ?? []) {
      if (dest === start || first.has(dest)) continue;
      if (!paths.has(dest)) paths.set(dest, []);
      paths.get(dest)!.push(via);
    }
  return [...paths]
    .map(([id, via]) => ({
      target: map.byId.get(id)!,
      via: via.map((n) => map.byId.get(n)!),
      score: via.reduce((s, n) => s + 1 / map.adjacent.get(n)!.size, 0),
    }))
    .sort((a, b) => b.score - a.score || a.target.title.localeCompare(b.target.title, 'zh'));
}
