import { useMemo, useState } from 'react';
import { Circle, Coordinates, LaTeX, Line, Mafs, MovablePoint, Point, Polygon, Vector } from 'mafs';
import { InlineMarkdown } from '../components/Markdown';
import { compileFigure, envOf, initialState, niceStep, type Pt, type Shape } from '../lib/figure';
import type { FigColor, Figure as FigureData } from '../lib/types';
import { Card, MathText } from './Shared';

const paint = (c: FigColor) => `var(--fig-${c})`;
const katexOptions = { throwOnError: false, strict: 'ignore' as const };
const show = (n: number) => String(Number(n.toFixed(6)));

function Tag({ label, color }: { label?: { at: Pt; tex: string }; color: FigColor }) {
  return label ? <LaTeX at={label.at} tex={label.tex} color={paint(color)} katexOptions={katexOptions}/> : null;
}

function ShapeView({ shape }: { shape: Exclude<Shape, { kind: 'movable' }> }) {
  const color = paint(shape.color);
  switch (shape.kind) {
    case 'path': return <>
      <path d={shape.d} style={{ fill: shape.fill ? color : 'none', fillOpacity: shape.fill, stroke: shape.stroke ? color : 'none',
        strokeWidth: shape.fill ? 1 : 2, strokeDasharray: shape.dashed ? 'var(--mafs-line-stroke-dash-style)' : undefined,
        strokeLinecap: 'round', strokeLinejoin: 'round', vectorEffect: 'non-scaling-stroke', transform: 'var(--mafs-view-transform)' }}/>
      <Tag label={shape.label} color={shape.color}/></>;
    case 'point': return <><Point x={shape.at[0]} y={shape.at[1]} color={color}/><Tag label={shape.label} color={shape.color}/></>;
    case 'vector': return <><Vector tail={shape.from} tip={shape.to} color={color} weight={2} style={shape.dashed ? 'dashed' : 'solid'}/><Tag label={shape.label} color={shape.color}/></>;
    case 'segment': return <><Line.Segment point1={shape.from} point2={shape.to} color={color} weight={2} style={shape.dashed ? 'dashed' : 'solid'}/><Tag label={shape.label} color={shape.color}/></>;
    case 'line': return <><Line.ThroughPoints point1={shape.through[0]} point2={shape.through[1]} color={color} weight={1.5} style={shape.dashed ? 'dashed' : 'solid'}/><Tag label={shape.label} color={shape.color}/></>;
    case 'circle': return <><Circle center={shape.center} radius={shape.r} color={color} weight={2} fillOpacity={shape.fill ? 0.15 : 0} strokeStyle={shape.dashed ? 'dashed' : 'solid'}/><Tag label={shape.label} color={shape.color}/></>;
    case 'polygon': return <><Polygon points={shape.points} color={color} weight={2} fillOpacity={shape.fill ? 0.15 : 0} strokeStyle={shape.dashed ? 'dashed' : 'solid'}/><Tag label={shape.label} color={shape.color}/></>;
    case 'text': return <LaTeX at={shape.at} tex={shape.tex} color={color} katexOptions={katexOptions}/>;
  }
}

/** widget:figure — curves, shapes and labels in one plane; sliders and draggable points change it live. */
export function Figure({ data }: { data: FigureData }) {
  const compiled = useMemo(() => compileFigure(data), [data]);
  const initial = useMemo(() => initialState(data), [data]);
  const [params, setParams] = useState(initial.params);
  const [points, setPoints] = useState(initial.points);
  const env = envOf(params, points);
  const shapes = compiled.shapes(env), readouts = compiled.readouts(env);
  const live = (data.params?.length ?? 0) > 0 || Object.keys(initial.points).length > 0;
  const changed = JSON.stringify([params, points]) !== JSON.stringify([initial.params, initial.points]);
  const [x0, x1] = data.x, [y0, y1] = data.y;
  const clamp = ([x, y]: Pt): Pt => [Math.min(x1, Math.max(x0, x)), Math.min(y1, Math.max(y0, y))];
  const axes = data.axes !== false, grid = data.grid !== false;
  // A tick label on the very edge of the range would be cut in half; leave it out.
  const ticks = ([lo, hi]: [number, number]) => axes ? (n: number) => (n - lo < 0.02 * (hi - lo) || hi - n < 0.02 * (hi - lo) ? '' : show(n)) : false as const;
  const height = data.height ?? 320;
  // Equal units: the plot box takes the figure's own proportions instead of letterboxing it.
  const box = data.equal ? { maxWidth: `${Math.round(height * (x1 - x0) / (y1 - y0))}px` } : undefined;
  const still = shapes.filter((s): s is Exclude<Shape, { kind: 'movable' }> => s.kind !== 'movable');
  const movable = shapes.filter((s): s is Extract<Shape, { kind: 'movable' }> => s.kind === 'movable');
  const described = [data.title, ...readouts.map(r => `${r.label} = ${r.text}`)].filter(Boolean).join('，');
  return <Card label="图" title={data.title}>
    {live && <div className="vector-sliders figure-controls">
      {(data.params ?? []).map(p => <label key={p.name}><span><MathText tex={p.label ?? p.name}/> = <output>{show(params[p.name])}</output></span>
        <input aria-label={`滑块 ${p.label ?? p.name}`} type="range" min={p.min} max={p.max} step={p.step ?? (p.max - p.min) / 100} value={params[p.name]}
          onChange={e => { const v = +e.target.value; setParams(old => ({ ...old, [p.name]: v })); }}/></label>)}
    </div>}
    <figure className="vector-figure">
      <div className={`vector-plot figure-plot${grid ? '' : ' no-grid'}`} style={box} role="img" aria-label={described || '图'}>
        <Mafs height={height} pan={false} zoom={false} viewBox={{ x: data.x, y: data.y, padding: 0 }} preserveAspectRatio={data.equal ? 'contain' : false}>
          {(axes || grid) && <Coordinates.Cartesian xAxis={{ lines: niceStep(x1 - x0), labels: ticks(data.x), axis: axes }} yAxis={{ lines: niceStep(y1 - y0), labels: ticks(data.y), axis: axes }}/>}
          {still.map((shape, i) => <ShapeView key={i} shape={shape}/>)}
          {movable.map(m => <g key={m.id}>
            <MovablePoint point={points[m.id]} color={paint(m.color)} onMove={p => setPoints(old => ({ ...old, [m.id]: clamp(p) }))}/>
            {m.label && <LaTeX at={[points[m.id][0] + 0.03 * (x1 - x0), points[m.id][1] + 0.07 * (y1 - y0)]} tex={m.label} color={paint(m.color)} katexOptions={katexOptions}/>}
          </g>)}
        </Mafs>
      </div>
      {(readouts.length > 0 || live || data.caption) && <figcaption className="figure-foot">
        {readouts.length > 0 && <p className="figure-readouts">{readouts.map(r => <span key={r.label}><MathText tex={r.label}/> = <output>{r.text}</output></span>)}</p>}
        {data.caption && <p className="figure-caption"><InlineMarkdown text={data.caption}/></p>}
        {live && <p className="figure-tools">{movable.length > 0 && <span>可以拖动带圈的点</span>}<button type="button" className="quiet" disabled={!changed}
          onClick={() => { setParams(initial.params); setPoints(initial.points); }}>复原</button></p>}
      </figcaption>}
    </figure>
  </Card>;
}
