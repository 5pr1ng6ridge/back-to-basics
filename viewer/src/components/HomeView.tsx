import { Fragment, useCallback, useEffect, useState } from 'react';
import { capture, getJson } from '../lib/api';
import { nodeHref } from '../lib/markdown';
import { statusLabel, useFocusRefresh } from '../lib/nodes';
import type { CaptureResult, Courses, CourseSummary, Fragments } from '../lib/types';
export function courseHref(id:string,unit?:string) {return `/c/${encodeURIComponent(id)}/${unit?`#/lesson/${encodeURIComponent(unit)}`:'#/outline'}`;}
export function legacyDestination(data:Courses,hash:string):string|null {
  return data.last&&(/^#\/lesson\/[^/]+$/.test(hash)||hash==='#/outline')?`/c/${encodeURIComponent(data.last)}/${hash}`:null;
}
function CourseRow({course}:{course:CourseSummary}) {
  const unit=course.bookmark?.unit??course.next_ready?.id;
  return <section className="home-course"><h2>{course.title}</h2><p className="muted">已完成 {course.units_done} / {course.units_total} 个单元{course.pending>0&&` · ${course.pending} 份作答待审阅`}</p>{course.bookmark?<p>上次学到：{course.bookmark.anchor??course.bookmark.unit}{course.bookmark.note&&<span className="muted">（{course.bookmark.note}）</span>}</p>:course.next_ready&&<p>下一单元：{course.next_ready.title}</p>}<div className="home-links">{unit&&<a href={courseHref(course.id,unit)}>继续学习</a>}<a href={courseHref(course.id)}>课程目录</a></div></section>;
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
      <textarea aria-labelledby="capture-title" rows={3} value={text} placeholder="一句话、一段摘抄、一个链接都行。不用分类，存下就好。" onChange={e=>change(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)){e.preventDefault();void save();}}}/>
      <div className="capture-actions"><button type="submit" className="primary" disabled={busy||!text.trim()}>{busy?'正在存…':'存下'}</button><span className="hint">Ctrl + Enter 也能存</span></div>
    </form>
    {error&&<p className="error" role="alert">{error}</p>}
    {saved&&!error&&<p className="capture-done" role="status">已存下。下次和 AI 对话时，它会帮这条找到位置。{saved.hints.length>0&&<> 原文里提到了{saved.hints.map((hint,i)=><Fragment key={hint.id}>{i>0?'、':''}<a href={nodeHref(hint.id)}>{hint.title}</a></Fragment>)}。</>} <a href={nodeHref(saved.id)}>打开这条</a></p>}
  </section>;
}
export function RecentFragments({data,error}:{data:Fragments|null;error:string}) {
  if(error)return <section className="home-fragments"><h2>最近碎片</h2><p className="muted">碎片暂时读取失败：{error}</p></section>;
  if(!data)return null;
  return <section className="home-fragments"><h2>最近碎片</h2>{data.pending>0&&<p className="muted">{data.pending} 条待归位，下次和 AI 对话时会处理。</p>}
    {data.fragments.length?<ul>{data.fragments.map(f=><li key={f.id}><a href={nodeHref(f.id)}>{f.title}</a><span className={`status-chip status-${f.status}`}>{statusLabel[f.status]}</span>{f.domain&&<span className="muted">{f.domain}</span>}{f.preview&&f.preview!==f.title&&<small className="muted">{f.preview}</small>}</li>)}</ul>:<p className="muted">还没有碎片。在上面贴一段试试。</p>}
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
  return <><header className="app-header"><strong>学习书桌</strong><nav aria-label="书桌导航"><a href="#/graph">知识图谱 →</a></nav></header><main className="home"><h1>继续你的学习</h1><div className="desk-start"><CaptureBox onSaved={fragments.load}/><a className="map-entry" href="#/graph"><strong>知识图谱 <span aria-hidden="true">↗</span></strong><span>从一条碎片出发，沿连线找笔记和下一步。</span><i aria-hidden="true">● ─── ● ─── ◉</i></a></div><RecentFragments data={fragments.data} error={fragments.error}/>{error?<p role="alert" className="load-warning">课程加载失败：{error} <button onClick={()=>window.location.reload()}>重新加载</button></p>:!data?<p className="empty-state">正在整理课程…</p>:<><p className="home-review muted">{data.due>0?`有 ${data.due} 项复习到期，可在学习对话中开始复习。`:'目前没有到期的复习。'}</p><div className="home-courses">{data.courses.filter(c=>c.kind!=='explore').map(c=><CourseRow key={c.id} course={c}/>)}{!data.courses.some(c=>c.kind!=='explore')&&<p className="empty-state">还没有课程。在学习对话中添加教材并创建课程。</p>}</div><section className="home-explore"><h2>自由探索</h2><p className="muted">{data.questions_open} 个待探索的问题</p>{data.courses.filter(c=>c.kind==='explore').map(c=><div key={c.id}>{c.recent.length?<ul>{c.recent.map(topic=><li key={topic.id}><a href={courseHref(c.id,topic.id)}>{topic.title}</a></li>)}</ul>:<p>在学习对话中提出问题，探索记录会出现在这里。</p>}<a href={courseHref(c.id)}>探索目录</a></div>)}</section></>}</main></>;
}
