import { Icon } from './Icon';
import { Fragment, useCallback, useEffect, useState } from 'react';
import { capture, getJson } from '../lib/api';
import { nodeHref } from '../lib/markdown';
import { statusLabel, useFocusRefresh } from '../lib/nodes';
import type { CaptureResult, Courses, CourseSummary, Fragments } from '../lib/types';
import { askClaude } from '../lib/ask';
import { originHref, originLabel, sortTracks, trackStatusLabel } from '../lib/tracks';
import { DeskHeader } from './DeskHeader';
export function courseHref(id:string,unit?:string) {return `/c/${encodeURIComponent(id)}/${unit?`#/lesson/${encodeURIComponent(unit)}`:'#/outline'}`;}
export function legacyDestination(data:Courses,hash:string):string|null {
  return data.last&&(/^#\/lesson\/[^/]+$/.test(hash)||hash==='#/outline')?`/c/${encodeURIComponent(data.last)}/${hash}`:null;
}
function Progress({done,total,unit='个单元'}:{done:number;total:number;unit?:string}) {
  const share=total?Math.round(done/total*100):0;
  return <div className="progress" role="img" aria-label={`已完成 ${done} / ${total} ${unit}`}><span style={{'--share':`${share}%`} as React.CSSProperties}/><b>{done}/{total}</b></div>;
}
const whereNext=(course:CourseSummary)=>course.bookmark?course.bookmark.anchor??course.bookmark.unit:course.next_ready?.title;
// The first thing on the desk: the course you were in, one click back to where you stopped.
function ContinueCard({course}:{course:CourseSummary}) {
  const unit=course.bookmark?.unit??course.next_ready?.id,where=whereNext(course);
  return <a className="continue-card" href={courseHref(course.id,unit)}>
    <span className="eyebrow">继续学习</span><strong>{course.title}</strong>{where&&<span className="continue-where">{where}</span>}
    <Progress done={course.units_done} total={course.units_total} unit={course.kind==='track'?'站':'个单元'}/><span className="continue-go" aria-hidden="true"><Icon name="next" size={24}/></span>
  </a>;
}
// A 支线 card: what it is for, where it came from, how far along it is.
function TrackCard({track}:{track:CourseSummary}) {
  const unit=track.bookmark?.unit??track.next_ready?.id,status=track.status??'active';
  return <section className={`home-course track-card track-${status}`}>
    <h3><a href={courseHref(track.id,unit)}>{track.title}</a></h3>
    {track.goal&&<p className="track-goal">{track.goal}</p>}
    <Progress done={track.units_done} total={track.units_total} unit="站"/>
    <div className="home-links">{track.origin&&<a className="track-origin" href={originHref(track.origin)}>从{originLabel(track.origin)}</a>}
      {status!=='active'&&<span className="status-chip">{trackStatusLabel[status]}</span>}<a href={courseHref(track.id)} title="目录"><Icon name="list" size={16}/>目录</a></div>
  </section>;
}
function CourseRow({course}:{course:CourseSummary}) {
  const unit=course.bookmark?.unit??course.next_ready?.id;
  return <section className="home-course"><h3><a href={courseHref(course.id,unit)}>{course.title}</a></h3><Progress done={course.units_done} total={course.units_total}/>
    <div className="home-links">{course.pending>0&&<span className="status-chip">{course.pending} 份作答待看</span>}<a href={courseHref(course.id)} title="目录"><Icon name="list" size={16}/>目录</a></div></section>;
}
const DRAFT_KEY='study-capture-draft';
function readDraft():string {try {return localStorage.getItem(DRAFT_KEY)??'';} catch {return '';}}
function keepDraft(text:string) {try {if(text)localStorage.setItem(DRAFT_KEY,text);else localStorage.removeItem(DRAFT_KEY);} catch {/* Private mode: the draft just isn't kept. */}}
export function CaptureBox({onSaved}:{onSaved:()=>void}) {
  const [text,setText]=useState(readDraft),[busy,setBusy]=useState(false),[saved,setSaved]=useState<CaptureResult|null>(null),[error,setError]=useState('');
  const change=(value:string)=>{setText(value);keepDraft(value);};
  async function save() {
    if(!text.trim()||busy)return;
    setBusy(true);setError('');
    try {const result=await capture(text);setSaved(result);change('');onSaved();}
    catch(e) {setError((e as Error).message);}
    finally {setBusy(false);}
  }
  return <section className="capture" aria-labelledby="capture-title"><h2 id="capture-title">随手贴</h2>
    <form onSubmit={e=>{e.preventDefault();void save();}}>
      <textarea aria-labelledby="capture-title" rows={2} value={text} placeholder="记下想法或摘抄…" onChange={e=>change(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)){e.preventDefault();void save();}}}/>
      <div className="capture-actions"><button type="submit" className="primary" disabled={busy||!text.trim()} title="存下（Ctrl + Enter）"><Icon name="save" size={16}/>{busy?'正在存…':'存下'}</button></div>
    </form>
    {error&&<p className="error" role="alert">{error}</p>}
    {saved&&!error&&<p className="capture-done" role="status">已存下 · <a href={nodeHref(saved.id)}>打开这条</a>{saved.hints.length>0&&<> · 提到了{saved.hints.map((hint,i)=><Fragment key={hint.id}>{i>0?'、':''}<a href={nodeHref(hint.id)}>{hint.title}</a></Fragment>)}</>}</p>}
  </section>;
}
export function RecentFragments({data,error}:{data:Fragments|null;error:string}) {
  if(error)return <section className="home-fragments"><h2>最近碎片</h2><p className="load-warning">碎片暂时读取失败：{error}</p></section>;
  if(!data)return null;
  return <section className="home-fragments"><div className="section-head"><h2>最近碎片</h2>{data.pending>0&&<button type="button" className="quiet" onClick={()=>askClaude('帮我把待归位的碎片归位。')}>归位 {data.pending} 条</button>}</div>
    {data.fragments.length?<ul>{data.fragments.map(f=><li key={f.id}><a href={nodeHref(f.id)}>{f.title}</a>{f.status!=='placed'&&<span className={`status-chip status-${f.status}`} title={f.domain??undefined}>{statusLabel[f.status]}</span>}</li>)}</ul>:<p className="empty-state">还没有碎片</p>}
  </section>;
}
function useFragments() {
  const [data,setData]=useState<Fragments|null>(null),[error,setError]=useState('');
  const load=useCallback(()=>{void getJson<Fragments>('/api/fragments?limit=8').then(value=>{
    // An older desk server has no fragment API; keep the course list usable instead of crashing.
    if(!Array.isArray(value?.fragments))throw new Error('书桌服务还不支持碎片，请重启书桌');
    setData(value);setError('');
  }).catch(e=>setError((e as Error).message));},[]);
  useEffect(load,[load]);useFocusRefresh(load);
  return {data,error,load};
}
const replaceLocation=(url:string)=>window.location.replace(url);
export function HomeView({replace=replaceLocation}:{replace?:(url:string)=>void}) {
  const [data,setData]=useState<Courses|null>(null),[error,setError]=useState('');
  const fragments=useFragments();
  useEffect(()=>{
    const controller=new AbortController();
    void getJson<Courses>('/api/courses',controller.signal).then(value=>{if(controller.signal.aborted)return;const target=legacyDestination(value,window.location.hash);if(target)replace(target);setData(value);}).catch(e=>{if(!controller.signal.aborted)setError((e as Error).message);});
    return ()=>controller.abort();
  },[replace]);
  const courses=data?.courses.filter(c=>c.kind!=='track')??[],tracks=sortTracks(data?.courses.filter(c=>c.kind==='track')??[]);
  // Continue wherever the last session was, a course or a track.
  const current=data?.courses.find(c=>c.id===data.last)??courses.find(c=>c.bookmark)??courses[0];
  return <><DeskHeader home actions={<><a href="#/graph" title="知识图谱" aria-label="知识图谱"><Icon name="graph"/><span>知识图谱</span></a><a href="#/settings" title="设置" aria-label="设置"><Icon name="settings"/></a></>}/><main className="home">
    {error?<p role="alert" className="load-warning">课程加载失败：{error} <button onClick={()=>window.location.reload()}>重新加载</button></p>
      :!data?<p className="empty-state">正在整理课程…</p>
      :current?<ContinueCard course={current}/>:<button type="button" className="continue-card empty" onClick={()=>askClaude('我想开一门新课：')}><strong>开一门课</strong><span className="continue-go" aria-hidden="true"><Icon name="next" size={24}/></span></button>}
    <CaptureBox onSaved={fragments.load}/>
    <div className="home-paths">{data&&<section className="home-section"><div className="section-head"><h2>课程</h2>{data.due>0&&<button type="button" className="quiet" onClick={()=>askClaude('开始今天的复习。')}>复习 {data.due} 项</button>}</div>
      <div className="home-courses">{courses.map(c=><CourseRow key={c.id} course={c}/>)}</div></section>}
    {data&&<section className="home-section"><div className="section-head"><h2>支线</h2><button type="button" className="quiet" onClick={()=>askClaude('我想开一条支线：')} aria-label="开一条支线" title="开一条支线"><Icon name="add" size={16}/>新支线</button></div>
      {tracks.length?<div className="home-courses">{tracks.map(t=><TrackCard key={t.id} track={t}/>)}</div>:<p className="empty-state">还没有支线</p>}</section>}
    </div><RecentFragments data={fragments.data} error={fragments.error}/>
  </main></>;
}
