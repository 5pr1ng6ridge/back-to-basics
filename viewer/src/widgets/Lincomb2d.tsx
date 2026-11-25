import { useContext, useEffect, useRef, useState } from 'react';
import { Coordinates, LaTeX, Line, Mafs, Point, Polygon, Vector } from 'mafs';
import { LessonContext } from '../components/Markdown';
import { attempt } from '../lib/api';
import { useSavedAttempt } from '../lib/attempts';
import type { AttemptEntry, Lincomb, Verdict } from '../lib/types';
import { Card, MathText, SubmissionMeta, VerdictView } from './Shared';
type V=[number,number];
export function Lincomb2d({data}:{data:Lincomb}) {
  const {unit}=useContext(LessonContext);
  const {saved,ready}=useSavedAttempt(data.id);
  const initialized=useRef(false),edited=useRef(false),userChange=useRef(false);
  const specs=data.vectors.map((_,i)=>({name:`c_${i+1}`,min:-3,max:3,step:0.5,value:1,...data.coeffs?.[i]}));
  if(specs.some(c=>c.min>c.max||c.value<c.min||c.value>c.max))throw new Error('系数的 min、value、max 必须依次递增');
  const [coeffs,setCoeffs]=useState(()=>specs.map(c=>c.value));
  const [result,setResult]=useState<Verdict|null>(null),[error,setError]=useState(''),[meta,setMeta]=useState<AttemptEntry|null>(null);
  useEffect(()=>{
    if(!ready||initialized.current)return;
    initialized.current=true;
    if(saved&&!edited.current&&Array.isArray(saved.answer)&&saved.answer.length===specs.length) {
      const restored=saved.answer.map(Number);
      if(restored.every(Number.isFinite))setCoeffs(restored);
    }
  },[ready,saved]);
  useEffect(()=>{if(saved){setResult(saved);setMeta(saved);}},[saved]);
  const points:V[]=[[0,0]];
  data.vectors.forEach((v,i)=>{const prev=points.at(-1)!;points.push([prev[0]+coeffs[i]*v.value[0],prev[1]+coeffs[i]*v.value[1]]);});
  const total=points.at(-1)!;const range=data.range??5;
  const hit=!!data.target&&Math.hypot(total[0]-data.target[0],total[1]-data.target[1])<=1e-9;
  const wasHit=useRef(false);
  async function send() {
    setError('');try{const value=await attempt(unit,data.id,'vector',coeffs.map(String));setResult(value);setMeta(old=>({...value,answer:coeffs.map(String),at:new Date().toISOString(),count:(old?.count??0)+1,reviewed:false}));}catch(e){setError((e as Error).message);}
  }
  // Only a learner gesture can trigger a submission; restoring coefficients cannot.
  useEffect(()=>{if(ready&&userChange.current&&hit&&!wasHit.current&&data.submit)void send();userChange.current=false;wasHit.current=hit;},[hit,coeffs,ready]);
  const base=data.vectors.find(v=>v.value.some(n=>n!==0))?.value;
  const plane=base&&data.vectors.some(v=>base[0]*v.value[1]-base[1]*v.value[0]!==0);
  const format=(v:V)=>`(${v.map(n=>Number(n.toFixed(8))).join(', ')})`;
  return <Card label="线性组合" title={data.title}><div className="vector-sliders">{specs.map((c,i)=><label key={i}><span><MathText tex={c.name}/> = <output>{coeffs[i]}</output></span><input aria-label={`系数 ${c.name}`} type="range" disabled={!ready} min={c.min} max={c.max} step={c.step} value={coeffs[i]} onChange={e=>{edited.current=true;userChange.current=true;setCoeffs(old=>old.map((v,k)=>k===i?+e.target.value:v));setResult(null);}}/></label>)}</div>
    <figure className="vector-figure"><div className="vector-plot" role="img" aria-label={`线性组合结果 ${format(total)}${data.target?`，目标 ${format(data.target)}`:''}`}><Mafs height={340} pan={false} zoom={false} viewBox={{x:[-range,range],y:[-range,range],padding:0}}>
      {data.showSpan&&(plane?<Polygon points={[[-range,-range],[range,-range],[range,range],[-range,range]]} color="var(--plot-accent)" fillOpacity={0.045} strokeOpacity={0}/>:base?<Line.ThroughPoints point1={[0,0]} point2={base} color="var(--plot-accent)" opacity={0.14} weight={8}/>:<Point x={0} y={0} color="var(--plot-accent)"/>)}
      <Coordinates.Cartesian subdivisions={false}/>
      {data.vectors.map((v,i)=><g key={i}><Vector tip={v.value} color="var(--muted)" weight={1.5} style="dashed"/><LaTeX at={[v.value[0],v.value[1]+range*0.09]} tex={v.name} color="var(--ink)" katexOptions={{throwOnError:false,strict:'ignore'}}/><Vector tail={points[i]} tip={points[i+1]} color="var(--ink)" weight={2} svgLineProps={{tabIndex:0,'aria-label':`第 ${i+1} 段，${format(points[i])} 到 ${format(points[i+1])}`,children:<title>{`${specs[i].name} × ${v.name}: ${format(points[i])} → ${format(points[i+1])}`}</title>}}/></g>)}
      <Vector tip={total} color="var(--plot-accent)" weight={3} svgLineProps={{tabIndex:0,'aria-label':`合向量 ${format(total)}`,children:<title>{`合向量 ${format(total)}`}</title>}}/>
      {data.target&&<><Point x={data.target[0]} y={data.target[1]} color="var(--ink)" svgCircleProps={{r:5,style:{fill:'var(--surface)',stroke:'var(--ink)',strokeWidth:2}}}/><LaTeX at={[data.target[0]+range*0.1,data.target[1]+range*0.1]} tex="b" color="var(--ink)"/></>}
    </Mafs></div><figcaption className="plot-legend"><span><i className="legend-mark dashed"/>原向量</span><span><i className="legend-mark"/>首尾相接</span><span><i className="legend-mark result"/>合向量 {format(total)}</span>{data.target&&<span>○ 目标 b {format(data.target)}</span>}</figcaption></figure>
    {hit&&<p className="completion" role="status">命中 b</p>}{result&&<VerdictView value={result}/ >}<SubmissionMeta entry={meta}/>{error&&<p className="error" role="alert">{error} <button onClick={()=>void send()}>重试提交</button></p>}
    <details className="vector-table"><summary>查看向量坐标</summary><table><thead><tr><th>向量</th><th>原坐标</th><th>系数</th><th>缩放后</th></tr></thead><tbody>{data.vectors.map((v,i)=><tr key={i}><th><MathText tex={v.name}/></th><td>{format(v.value)}</td><td>{coeffs[i]}</td><td>{format([coeffs[i]*v.value[0],coeffs[i]*v.value[1]])}</td></tr>)}<tr><th>合向量</th><td colSpan={3}>{format(total)}</td></tr>{data.target&&<tr><th>目标 b</th><td colSpan={3}>{format(data.target)}</td></tr>}</tbody></table></details>
  </Card>;
}
