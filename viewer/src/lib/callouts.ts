// Obsidian callouts: a blockquote whose first line is `[!type]`, `[!type]-` (folded) or `[!type]+` (foldable, open),
// optionally followed by a title. Lessons use them for 拓展 boxes; notes written in Obsidian render the same way.
interface MdNode { type: string; value?: string; children?: MdNode[]; data?: { hName?: string; hProperties?: Record<string, unknown> } }

const MARKER = /^\[!([^\]\s]+)\]([+-]?)[ \t]*/;
// Labels shown when a callout has no title, and as the small tag before a title.
export const CALLOUT_LABELS: Record<string, string> = {
  extend: '拓展', 拓展: '拓展', note: '补充', info: '说明', tip: '提示', hint: '提示', important: '要点',
  abstract: '要点', summary: '要点', tldr: '要点', example: '例', question: '想一想', faq: '想一想', help: '想一想',
  warning: '注意', caution: '注意', attention: '注意', danger: '易错', error: '易错', bug: '易错',
  success: '小结', check: '小结', done: '小结', quote: '引文', cite: '引文', todo: '待办', failure: '反例', fail: '反例', missing: '反例',
};
// Colour family per type; anything unknown looks like a note.
const TONES: Record<string, string> = { extend: 'accent', 拓展: 'accent', warning: 'warning', caution: 'warning', attention: 'warning',
  danger: 'error', error: 'error', bug: 'error', failure: 'error', fail: 'error', missing: 'error', success: 'success', check: 'success', done: 'success' };

/** Split a paragraph's inline nodes at its first line break: [title, body]. */
function splitFirstLine(nodes: MdNode[]): [MdNode[], MdNode[]] {
  for (let i = 0; i < nodes.length; i++) {
    const node = nodes[i];
    if (node.type === 'break') return [nodes.slice(0, i), nodes.slice(i + 1)];
    if (node.type === 'text' && node.value?.includes('\n')) {
      const at = node.value.indexOf('\n');
      const head = node.value.slice(0, at), tail = node.value.slice(at + 1);
      return [[...nodes.slice(0, i), ...(head ? [{ ...node, value: head }] : [])], [...(tail ? [{ ...node, value: tail }] : []), ...nodes.slice(i + 1)]];
    }
  }
  return [nodes, []];
}

function transform(node: MdNode) {
  node.children?.forEach(transform);
  if (node.type !== 'blockquote') return;
  const first = node.children?.[0], lead = first?.children?.[0];
  if (first?.type !== 'paragraph' || lead?.type !== 'text') return;
  const match = MARKER.exec(lead.value ?? '');
  if (!match) return;
  const type = match[1].toLowerCase(), fold = match[2];
  const inline = [{ ...lead, value: (lead.value ?? '').slice(match[0].length) }, ...first.children!.slice(1)];
  const [rawTitle, body] = splitFirstLine(inline);
  const title = rawTitle.filter(n => !(n.type === 'text' && !n.value?.trim()));
  const label = CALLOUT_LABELS[type] ?? match[1];
  node.data = { hName: fold ? 'details' : 'aside', hProperties: {
    className: ['callout', `callout-${TONES[type] ?? 'note'}`], dataCallout: type, ...(fold === '+' ? { open: true } : {}) } };
  const heading: MdNode = { type: 'paragraph', children: title,
    data: { hName: fold ? 'summary' : 'div', hProperties: { className: ['callout-title'], dataLabel: label, ...(title.length ? {} : { dataBare: true }) } } };
  const rest = body.length ? [{ type: 'paragraph', children: body } as MdNode] : [];
  node.children = [heading, ...rest, ...node.children!.slice(1)];
}

export function remarkCallouts() { return (tree: MdNode) => transform(tree); }
