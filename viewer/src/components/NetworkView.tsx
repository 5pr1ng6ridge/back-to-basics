import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { getJson } from '../lib/api';
import { kindName, useFocusRefresh } from '../lib/nodes';
import { nodeHref } from '../lib/markdown';
import { graphHref, layoutNetwork, recommendations, type Network } from '../lib/network';
import { InlineMarkdown } from './Markdown';
import { StarChart } from './StarChart';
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
  const map = useMemo(() => (data ? layoutNetwork(data) : null), [data]);
  const at = params.get('at'),
    selected = at ? map?.byId.get(at) : null;
  const needle = query.trim().toLocaleLowerCase();
  const results = (map?.stars ?? []).filter(
    (s) =>
      (!domain || s.own.includes(domain) || 'domain:' + s.node.domain === domain) &&
      [s.node.title, s.node.id, ...s.node.aliases].some((label) =>
        label.toLocaleLowerCase().includes(needle),
      ),
  );
  const matches = new Set(results.map((s) => s.node.id));
  const suggestions = map && selected ? recommendations(map, selected.id) : [];
  const domains = [...new Set(data?.nodes.map((n) => n.domain) ?? [])].sort();
  return (
    <>
      <header className="app-header">
        <strong>学习书桌</strong>
        <nav>
          <a href="/">书桌首页</a>
        </nav>
      </header>
      <main className="network atlas">
        <div className="atlas-head">
          <div>
            <h1>知识图谱</h1>
            {map && (
              <p>
                {map.stars.length} 个节点 · {map.edges.length} 条连线
              </p>
            )}
          </div>
          {map && map.stars.length > 0 && (
            <div className="atlas-find">
              <input
                type="search"
                placeholder="搜索标题或别名"
                aria-label="搜索节点"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
              <select aria-label="课程或学科" value={domain} onChange={(e) => setDomain(e.target.value)}>
                <option value="">全部课程与学科</option>
                {map.tracks
                  .filter((t) => t.key.startsWith('course:'))
                  .map((t) => (
                    <option key={t.key} value={t.key}>
                      {t.label}
                    </option>
                  ))}
                {domains.map((d) => (
                  <option key={d} value={'domain:' + d}>
                    {d}
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>
        {error && (
          <p role="alert">
            {error} <button onClick={load}>重新加载</button>
          </p>
        )}
        {!map && !error && <p>正在读取笔记…</p>}
        {map && !map.stars.length && (
          <p>
            知识库里还没有节点。<a href="/">回到书桌记一条碎片</a>
          </p>
        )}
        {map && map.stars.length > 0 && (
          <>
            {(needle || domain) && (
              <div className="star-results" aria-label="匹配节点">
                <small>{results.length} 个匹配</small>
                {results.map(({ node }) => (
                  <a key={node.id} href={graphHref(node.id)}>
                    {node.title}
                  </a>
                ))}
              </div>
            )}
            <StarChart map={map} selected={selected?.id ?? null} matches={matches} />
            <div className="atlas-caption">
              <span>滚轮或双指缩放，拖动画布平移。</span>
              <span>横向参考课程顺序与已记录的前置知识；渐变表示跨线联系。</span>
            </div>
            {at && !selected && <p role="status">这个节点已移除。</p>}
            {selected && (
              <div className="atlas-detail">
                <section>
                  <small>
                    {kindName(selected.kind)} · {selected.domain}
                  </small>
                  <h2>
                    <a href={nodeHref(selected.id)}>{selected.title}</a>
                  </h2>
                  {selected.summary && (
                    <p>
                      <InlineMarkdown text={selected.summary} />
                    </p>
                  )}
                  <a href="#/graph">取消高亮</a>
                </section>
                <section>
                  <h2>拓展方向</h2>
                  {suggestions.length ? (
                    <ul>
                      {suggestions.map(({ target, via }) => (
                        <li key={target.id}>
                          <a href={graphHref(target.id)}>{target.title}</a>
                          <small>
                            经过{' '}
                            {via.map((n, i) => (
                              <span key={n.id}>
                                {i ? '、' : ''}
                                <a href={nodeHref(n.id)}>{n.title}</a>
                              </span>
                            ))}
                          </small>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p>目前还没有隔一个节点能接上的笔记。</p>
                  )}
                </section>
              </div>
            )}
          </>
        )}
      </main>
    </>
  );
}
