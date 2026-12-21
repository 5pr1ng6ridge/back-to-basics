import { Icon } from './Icon';
import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { graphHref, type StarMap } from '../lib/network';
import { nodeHref } from '../lib/markdown';

type Point = { x: number; y: number };
type Camera = { zoom: number; pan: Point };
const home: Camera = { zoom: 1, pan: { x: 0, y: 0 } };
const distance = (a: Point, b: Point) => Math.hypot(a.x - b.x, a.y - b.y);
const midpoint = (a: Point, b: Point) => ({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 });
function around(old: Camera, factor: number, anchor: Point, to: Point = anchor): Camera {
  const zoom = Math.max(0.3, Math.min(10, old.zoom * factor));
  const k = zoom / old.zoom;
  return { zoom, pan: { x: to.x + (old.pan.x - anchor.x) * k, y: to.y + (old.pan.y - anchor.y) * k } };
}
export function StarChart({
  map,
  selected,
  matches,
}: {
  map: StarMap;
  selected: string | null;
  matches: Set<string>;
}) {
  const panel = useRef<HTMLElement>(null),
    svg = useRef<SVGSVGElement>(null);
  const [size, setSize] = useState({ width: 1000, height: 520 }),
    [camera, setCamera] = useState<Camera>(home),
    [expanded, setExpanded] = useState(false);
  const pointers = useRef(new Map<number, Point>()),
    dragged = useRef(false),
    origin = useRef<Point>({ x: 0, y: 0 });
  const friends = selected ? map.adjacent.get(selected) : null;
  const current = selected ? map.byStar.get(selected) : null;
  const fit = Math.min(size.width / map.width, size.height / map.height);
  const scale = fit * camera.zoom;
  const center = { x: size.width / 2, y: size.height / 2 };
  const overview = scale < 0.57;
  const landmarks = new Set(map.tracks.map((t) => map.stars.find((s) => s.own.includes(t.key))?.node.id));
  useLayoutEffect(() => {
    const el = svg.current!;
    const resize = () => {
      const { width, height } = el.getBoundingClientRect();
      if (width && height) setSize({ width, height });
    };
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  function local(clientX: number, clientY: number): Point {
    const rect = svg.current!.getBoundingClientRect();
    return { x: clientX - rect.left - rect.width / 2, y: clientY - rect.top - rect.height / 2 };
  }
  useEffect(() => {
    const el = svg.current!;
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      const at = local(e.clientX, e.clientY);
      const delta = e.deltaY * (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? el.clientHeight : 1);
      setCamera((c) => around(c, Math.exp(-Math.max(-500, Math.min(500, delta)) * 0.0018), at));
    };
    el.addEventListener('wheel', wheel, { passive: false });
    return () => el.removeEventListener('wheel', wheel);
  }, []);
  useEffect(() => {
    const sync = () => setExpanded(document.fullscreenElement === panel.current);
    const esc = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setExpanded(false);
    };
    document.addEventListener('fullscreenchange', sync);
    document.addEventListener('keydown', esc);
    return () => {
      document.removeEventListener('fullscreenchange', sync);
      document.removeEventListener('keydown', esc);
    };
  }, []);
  async function toggleFull() {
    if (expanded) {
      if (document.fullscreenElement === panel.current) await document.exitFullscreen();
      setExpanded(false);
      return;
    }
    setExpanded(true);
    try {
      await panel.current?.requestFullscreen?.();
    } catch {
      /* Embedded views use the same viewport-sized panel. */
    }
  }
  const zoom = (factor: number) => setCamera((c) => around(c, factor, { x: 0, y: 0 }));
  return (
    <section className={'star-panel' + (expanded ? ' expanded' : '')} ref={panel} aria-label="全库星图">
      <div className="star-top">
        <div className="star-direction">
          基础 <span>⟶</span> 延伸
        </div>
        <div className="star-tools">
          <button onClick={() => zoom(1 / 1.35)} title="缩小" aria-label="缩小" disabled={camera.zoom <= 0.3}>
            −
          </button>
          <output aria-label="缩放比例">{Math.round(camera.zoom * 100)}%</output>
          <button onClick={() => zoom(1.35)} title="放大" aria-label="放大" disabled={camera.zoom >= 10}>
            ＋
          </button>
          <button onClick={() => setCamera(home)}>适配全图</button>
          <button onClick={() => void toggleFull()} aria-pressed={expanded} aria-label={expanded?'退出全屏':'全屏'} title={expanded?'退出全屏':'全屏'}>
            <Icon name={expanded?'shrink':'expand'} size={16}/>
          </button>
        </div>
      </div>
      <svg
        ref={svg}
        className="star-sky"
        aria-label="知识网络，可拖动平移、滚轮缩放"
        tabIndex={0}
        viewBox={`0 0 ${size.width} ${size.height}`}
        onKeyDown={(e) => {
          const move: Record<string, Point> = {
            ArrowLeft: { x: 50, y: 0 },
            ArrowRight: { x: -50, y: 0 },
            ArrowUp: { x: 0, y: 50 },
            ArrowDown: { x: 0, y: -50 },
          };
          if (move[e.key]) {
            e.preventDefault();
            const by = move[e.key];
            setCamera((c) => ({ ...c, pan: { x: c.pan.x + by.x, y: c.pan.y + by.y } }));
          } else if (['+', '=', '-', '0'].includes(e.key)) {
            e.preventDefault();
            if (e.key === '0') setCamera(home);
            else zoom(e.key === '-' ? 1 / 1.35 : 1.35);
          }
        }}
        onPointerDown={(e) => {
          if (e.button !== 0) return;
          const p = local(e.clientX, e.clientY);
          if (!pointers.current.size) {
            dragged.current = false;
            origin.current = p;
          }
          pointers.current.set(e.pointerId, p);
          // Capture on the pressed element so a stationary tap still activates its link.
          (e.target as Element).setPointerCapture(e.pointerId);
        }}
        onPointerMove={(e) => {
          const points = pointers.current,
            prev = points.get(e.pointerId);
          if (!prev) return;
          const next = local(e.clientX, e.clientY);
          const other = [...points].find(([id]) => id !== e.pointerId)?.[1];
          if (other) {
            dragged.current = true;
            const factor = distance(next, other) / Math.max(1, distance(prev, other));
            setCamera((c) => around(c, factor, midpoint(prev, other), midpoint(next, other)));
          } else {
            if (!dragged.current && distance(next, origin.current) < 3) return;
            dragged.current = true;
            setCamera((c) => ({
              ...c,
              pan: { x: c.pan.x + next.x - prev.x, y: c.pan.y + next.y - prev.y },
            }));
          }
          points.set(e.pointerId, next);
        }}
        onLostPointerCapture={(e) => pointers.current.delete(e.pointerId)}
        onPointerUp={(e) => pointers.current.delete(e.pointerId)}
        onPointerCancel={(e) => pointers.current.delete(e.pointerId)}
        onClickCapture={(e) => {
          if (dragged.current && e.detail) {
            e.preventDefault();
            e.stopPropagation();
          }
        }}
      >
        <defs>
          {map.stars.map(
            (s, i) =>
              s.colors.length > 1 && (
                <linearGradient id={`star-fill-${i}`} key={s.node.id}>
                  {s.colors.flatMap((c, k) => {
                    const before = s.colors.slice(0, k).reduce((sum, item) => sum + item.weight, 0);
                    return [
                      <stop key={k + 'a'} offset={before} stopColor={c.color} />,
                      <stop key={k + 'b'} offset={before + c.weight * 0.65} stopColor={c.color} />,
                    ];
                  })}
                </linearGradient>
              ),
          )}
        </defs>
        <g
          data-camera=""
          transform={`translate(${center.x + camera.pan.x} ${center.y + camera.pan.y}) scale(${scale}) translate(${-map.width / 2} ${-map.height / 2})`}
        >
          {map.edges.map((e) => {
            const a = map.byStar.get(e.source)!,
              b = map.byStar.get(e.target)!;
            const lit = selected === e.source || selected === e.target;
            const visible = matches.has(e.source) && matches.has(e.target);
            const bend = (b.x - a.x) * 0.42;
            return (
              <path
                key={JSON.stringify([e.source, e.target])}
                d={`M ${a.x} ${a.y} C ${a.x + bend} ${a.y}, ${b.x - bend} ${b.y}, ${b.x} ${b.y}`}
                fill="none"
                stroke={lit ? 'var(--ink)' : a.colors[0].color}
                opacity={!visible ? 0.075 : lit ? 0.95 : selected ? 0.17 : 0.44}
                strokeWidth={lit ? 1.8 : 1.05}
                vectorEffect="non-scaling-stroke"
              />
            );
          })}
          {map.stars.map((s, i) => {
            const n = s.node,
              chosen = selected === n.id,
              lit = chosen || friends?.has(n.id),
              text = Array.from(n.title);
            return (
              <g
                key={n.id}
                data-id={n.id}
                transform={`translate(${s.x} ${s.y})`}
                opacity={!matches.has(n.id) ? 0.22 : selected && !lit ? 0.55 : 1}
              >
                <a
                  href={graphHref(n.id)}
                  aria-label={n.title}
                  aria-current={chosen ? 'location' : undefined}
                  className="star"
                >
                  <title>
                    {n.title} · {s.own.map((k) => map.tracks.find((t) => t.key === k)?.label).join(' / ')}
                  </title>
                  <circle r={Math.max(12, 8 / scale)} fill="transparent" />
                  <circle
                    className="star-ring"
                    r="10.5"
                    opacity={chosen ? 1 : 0}
                    fill="none"
                    stroke={s.colors[0].color}
                    strokeWidth="1.4"
                  />
                  <circle
                    r={Math.max(
                      chosen ? 6.5 : n.kind === 'fragment' ? 4.3 : 5.5,
                      (chosen ? 3.8 : 2.5) / scale,
                    )}
                    fill={s.colors.length > 1 ? `url(#star-fill-${i})` : s.colors[0].color}
                  />
                  {(!overview ||
                    chosen ||
                    (matches.has(n.id) && (landmarks.has(n.id) || matches.size === 1))) && (
                    <text
                      x={overview ? 7 / scale : 11}
                      y="4"
                      className="star-label"
                      style={overview ? { fontSize: 9 / scale } : undefined}
                    >
                      {text.length > 14 ? text.slice(0, 13).join('') + '…' : n.title}
                    </text>
                  )}
                </a>
              </g>
            );
          })}
        </g>
      </svg>
      <div className="star-foot">
        <div className="star-legend" aria-label="颜色图例">
          {map.tracks.map((t) => (
            <span key={t.key}>
              <i style={{ background: t.color }} />
              {t.label}
            </span>
          ))}
        </div>
        <div className="star-selection">
          {current && (
            <a className="star-open" href={nodeHref(current.node.id)}>
              阅读《{current.node.title}》 ↗
            </a>
          )}
        </div>
      </div>
    </section>
  );
}
