import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { getJson } from '../lib/api';
import { nodeHref } from '../lib/markdown';
import { kindName, useFocusRefresh } from '../lib/nodes';
import { exploreMap, graphHref, type MapNode, type Network } from '../lib/network';
import { InlineMarkdown } from './Markdown';

const stepX = 234,
  stepY = 78,
  boxW = 184,
  boxH = 60;
function Diagram({ data, start, all }: { data: Network; start: MapNode; all: boolean }) {
  const { positions, suggestions } = useMemo(() => exploreMap(data, start.id, all), [data, start.id, all]);
  const places = [...positions.values()];
  const width = (Math.max(...places.map((p) => p.col)) + 1) * stepX;
  const height = (Math.max(...places.map((p) => p.row)) + 1) * stepY + 20;
  const drawn = new Set<string>();
  return (
    <>
      <div className="map-heading">
        <h2>{start.title}</h2>
        <a href={nodeHref(start.id)}>阅读{start.kind === 'fragment' ? '碎片' : '笔记'} →</a>
      </div>
      <p className="map-legend">从左向右每列多走一步。实线表示两端已有引用关系，点击节点可从那里继续。</p>
      <div className="map-scroll" tabIndex={0} aria-label="知识连线，可横向滚动">
        <div className="map-canvas" style={{ width, height }}>
          <svg width={width} height={height} aria-hidden="true">
            {data.edges.map((e) => {
              const a = positions.get(e.source),
                b = positions.get(e.target);
              const key = JSON.stringify([e.source, e.target].sort());
              if (!a || !b || drawn.has(key)) return null;
              drawn.add(key);
              const [from, to] = a.col <= b.col ? [a, b] : [b, a];
              const x = 16 + from.col * stepX + boxW,
                y = 16 + from.row * stepY + boxH / 2;
              const same = from.col === to.col;
              const end = 16 + to.col * stepX + (same ? boxW : 0),
                ey = 16 + to.row * stepY + boxH / 2;
              const mid = same ? x + 24 : (x + end) / 2;
              return <path key={key} d={`M${x} ${y} C${mid} ${y} ${mid} ${ey} ${end} ${ey}`} />;
            })}
          </svg>
          {places.map(({ node, col, row }) => (
            <a
              key={node.id}
              href={graphHref(node.id, all)}
              className={`map-node ${node.id === start.id ? 'chosen' : ''}`}
              aria-current={node.id === start.id ? 'location' : undefined}
              style={{ left: 16 + col * stepX, top: 16 + row * stepY, width: boxW, height: boxH }}
              title={node.title}
            >
              <small>{kindName(node.kind)}</small>
              <strong>{node.title}</strong>
            </a>
          ))}
        </div>
      </div>
      <section className="map-recommend">
        <h2>拓展方向</h2>
        {suggestions.length ? (
          <ul>
            {suggestions.map(({ target, via }) => (
              <li key={target.id}>
                <a href={graphHref(target.id)}>{target.title}</a>
                <p>
                  经过{' '}
                  {via.map((n, i) => (
                    <span key={n.id}>
                      {i > 0 ? '、' : ''}
                      <a href={nodeHref(n.id)}>{n.title}</a>
                    </span>
                  ))}
                </p>
                {target.summary && (
                  <div>
                    <InlineMarkdown text={target.summary} />
                  </div>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">目前还没有隔一个节点能接上的笔记。</p>
        )}
      </section>
    </>
  );
}
export function NetworkView({ params }: { params: URLSearchParams }) {
  const [data, setData] = useState<Network | null>(null),
    [error, setError] = useState('');
  const [query, setQuery] = useState(''),
    [domain, setDomain] = useState('');
  const controller = useRef<AbortController | null>(null);
  const load = useCallback(() => {
    controller.current?.abort();
    const request = new AbortController();
    controller.current = request;
    getJson<Network>('/api/network', request.signal)
      .then((value) => {
        if (request.signal.aborted) return;
        if (!Array.isArray(value.nodes) || !Array.isArray(value.edges))
          throw new Error('请重启书桌以加载知识图谱。');
        setData(value);
        setError('');
      })
      .catch((e) => {
        if (!request.signal.aborted) setError(String(e.message));
      });
  }, []);
  useEffect(() => {
    document.title = '知识图谱 · 学习书桌';
    load();
    return () => controller.current?.abort();
  }, [load]);
  useFocusRefresh(load);
  const nodes = data?.nodes ?? [],
    at = params.get('at'),
    all = params.get('view') === 'all';
  const start =
    nodes.find((n) => n.id === at) ??
    nodes
      .filter((n) => n.kind === 'fragment')
      .sort((a, b) => (b.captured ?? '').localeCompare(a.captured ?? ''))[0] ??
    nodes[0];
  const needle = query.trim().toLocaleLowerCase();
  const results = nodes.filter(
    (n) =>
      (!domain || n.domain === domain) &&
      [n.title, n.id, ...n.aliases].some((s) => s.toLocaleLowerCase().includes(needle)),
  );
  return (
    <>
      <header className="app-header">
        <strong>学习书桌</strong>
        <nav>
          <a href="/">书桌首页</a>
        </nav>
      </header>
      <main className="network">
        <h1>知识图谱</h1>
        {error && (
          <p role="alert">
            {error} <button onClick={load}>重新加载</button>
          </p>
        )}
        {!data && !error && <p>正在读取笔记…</p>}
        {data && !nodes.length && (
          <p>
            知识库里还没有节点。<a href="/">回到书桌记一条碎片</a>
          </p>
        )}
        {data && start && (
          <>
            <div className="network-layout">
              <aside className="map-library">
                <h2>
                  笔记与碎片 <small>{nodes.length}</small>
                </h2>
                <input
                  type="search"
                  aria-label="搜索节点"
                  placeholder="搜索标题或别名"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                />
                <select aria-label="学科" value={domain} onChange={(e) => setDomain(e.target.value)}>
                  <option value="">全部学科</option>
                  {[...new Set(nodes.map((n) => n.domain))].sort().map((d) => (
                    <option key={d}>{d}</option>
                  ))}
                </select>
                <ul>
                  {results.map((n) => (
                    <li key={n.id}>
                      <a
                        aria-current={n.id === start.id ? 'location' : undefined}
                        href={graphHref(n.id, all)}
                      >
                        {n.title}
                      </a>
                    </li>
                  ))}
                </ul>
                {!results.length && <p>没有匹配的节点</p>}
              </aside>
              <section className="map-work">
                {at && at !== start.id && <p role="status">原节点已移除，已显示其他起点。</p>}
                <nav className="map-switch" aria-label="图谱范围">
                  <a aria-current={!all ? 'page' : undefined} href={graphHref(start.id)}>
                    附近两步
                  </a>
                  <a aria-current={all ? 'page' : undefined} href={graphHref(start.id, true)}>
                    全库图谱
                  </a>
                </nav>
                <Diagram key={`${start.id}/${all}`} data={data} start={start} all={all} />
              </section>
            </div>
          </>
        )}
      </main>
    </>
  );
}
