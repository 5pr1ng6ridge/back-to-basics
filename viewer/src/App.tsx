import { Icon } from './components/Icon';
import { useCallback, useContext, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { getJson } from './lib/api';
import type { Bookmark, CourseData, Unit } from './lib/types';
import { LessonContext } from './components/Markdown';
import { LessonView } from './components/LessonView';
import { LessonContinue } from './components/LessonContinue';
import { OutlineView } from './components/OutlineView';
import { HomeView } from './components/HomeView';
import { NetworkView } from './components/NetworkView';
import { NodeView } from './components/NodeView';
import { SettingsView } from './components/SettingsView';
import { nodeFromHash } from './lib/nodes';
import { CHANGED_EVENT } from './lib/chat';
import { PagePanel, clampPaneWidth, readPaneWidth } from './components/PagePanel';
import { ChatWidth, DeskShell } from './components/ChatPanel';
import { DeskHeader } from './components/DeskHeader';
import { setCiteHandler } from './lib/deskContext';
import { setCourseKeys } from './lib/mathkeys';
function unitFromHash(hash:string):string|null {try {return /^#\/lesson\/([^/]+)$/.test(hash)?decodeURIComponent(hash.slice('#/lesson/'.length)):null;}catch{return null;}}
function navigate(unit:string){window.location.hash=`/lesson/${encodeURIComponent(unit)}`;}
const lessonHref=(id:string)=>`#/lesson/${encodeURIComponent(id)}`;
// The end of every lesson points somewhere: the next readable unit, or back to the outline after the last one.
export function UnitPager({units,unit,track=false}:{units:Unit[];unit:string;track?:boolean}) {
  const step=track?'站':'节';
  const readable=units.filter(u=>u.has_lesson),index=readable.findIndex(u=>u.id===unit);
  if(index<0)return null;
  const prev=readable[index-1],next=readable[index+1];
  // Later units may simply not be written yet; only a course without any is really finished.
  const more=units.slice(units.findIndex(u=>u.id===unit)+1).some(u=>!u.has_lesson&&u.mode!=='skip');
  return <nav className="unit-pager" aria-label="上一节与下一节">
    {prev?<a href={lessonHref(prev.id)} rel="prev"><span>上一{step}</span>{prev.title}</a>:<span/>}
    {next?<a href={lessonHref(next.id)} rel="next" className="next"><span>下一{step}</span>{next.title}</a>:<a href="#/outline" className="next"><span>{more?'讲义写到这里':track?'这是目前最后一站':'这门课读完了'}</span>回到目录</a>}
  </nav>;
}
export default function App() {
  return <DeskShell>{/^\/c\/[^/]+\/$/.test(window.location.pathname)?<CourseApp/>:<RootApp/>}</DeskShell>;
}
export function RootApp() {
  const [hash,setHash]=useState(window.location.hash);
  useEffect(()=>{const change=()=>setHash(window.location.hash);window.addEventListener('hashchange',change);return ()=>window.removeEventListener('hashchange',change);},[]);
  const node=nodeFromHash(hash);
  if (hash === '#/graph' || hash.startsWith('#/graph?')) {
    return <NetworkView params={new URLSearchParams(hash.split('?')[1])}/>;
  }
  if(hash==='#/settings')return <SettingsView/>;
  return node!==null?<NodeView key={node} id={node}/>:<HomeView/>;
}
export function CourseApp() {
  const [data,setData]=useState<CourseData|null>(null),[error,setError]=useState(''),[hash,setHash]=useState(window.location.hash),[follow,setFollow]=useState(true),[connected,setConnected]=useState(false),[revision,setRevision]=useState<Record<string,number>>({}),[citation,setCitation]=useState<{sid:string;printed:string}|null>(null);
  const [paneOpen,setPaneOpen]=useState(false),[paneWidth,setPaneWidth]=useState(()=>clampPaneWidth(readPaneWidth())),[headerHeight,setHeaderHeight]=useState(72),[attemptRevision,setAttemptRevision]=useState<Record<string,number>>({}),[cited,setCited]=useState<string[]>([]);
  const header=useRef<HTMLElement>(null);
  useLayoutEffect(()=>{
    if(!header.current)return;
    const update=()=>setHeaderHeight(header.current?.getBoundingClientRect().height||72);update();
    if(typeof ResizeObserver==='undefined')return;
    const observer=new ResizeObserver(update);observer.observe(header.current);return ()=>observer.disconnect();
  },[]);
  // The source pane shares the row with a docked Claude sidebar, so it gets whatever width the sidebar leaves.
  const chatWidth=useContext(ChatWidth),room=useCallback(()=>window.innerWidth-chatWidth,[chatWidth]);
  useEffect(()=>{
    const change=()=>setPaneWidth(old=>clampPaneWidth(old,room()));change();
    window.addEventListener('resize',change);return ()=>window.removeEventListener('resize',change);
  },[room]);
  const followRef=useRef(follow);followRef.current=follow;
  const bookmarkRef=useRef<Bookmark|null>(null);
  const openCite=useCallback((sid:string,printed:string)=>{setCitation({sid,printed});setCited(old=>old.includes(sid)?old:[...old,sid]);setPaneOpen(true);},[]);
  const closePanel=useCallback(()=>setPaneOpen(false),[]);
  useEffect(()=>{setCiteHandler(openCite);return ()=>setCiteHandler(null);},[openCite]);
  useEffect(()=>{const change=()=>setHash(window.location.hash);window.addEventListener('hashchange',change);return ()=>window.removeEventListener('hashchange',change);},[]);
  useEffect(()=>{
    let controller:AbortController|undefined,loaded=false,opened=false;
    let latestProgress:{bookmark:Bookmark|null;units:Unit[]}|null=null;
    function loadCourse(resync=false) {
      controller?.abort();controller=new AbortController();
      const {signal}=controller,previousProgress=latestProgress;
      void getJson<CourseData>('api/course',signal).then(value=>{
        if(signal.aborted)return;
        const current=latestProgress!==previousProgress&&latestProgress?{...value,...latestProgress}:value;
        loaded=true;setData(current);setError('');bookmarkRef.current=current.bookmark;
        if(resync&&followRef.current&&current.bookmark?.unit)navigate(current.bookmark.unit);
        else if(!window.location.hash||window.location.hash==='#') {if(current.bookmark?.unit)navigate(current.bookmark.unit);else window.location.hash='/outline';}
      }).catch(e=>{if(!signal.aborted&&!loaded)setError((e as Error).message);});
    }
    loadCourse();
    const events=new EventSource('api/events');
    events.onopen=()=>{
      setConnected(true);
      const current=unitFromHash(window.location.hash);
      if(current)setRevision(old=>({...old,[current]:(old[current]??0)+1}));
      loadCourse(opened);opened=true;
    };events.onerror=()=>setConnected(false);
    const lesson=(event:MessageEvent<string>)=>{try{const payload=JSON.parse(event.data) as {unit:string};if(typeof payload.unit==='string')setRevision(old=>({...old,[payload.unit]:(old[payload.unit]??0)+1}));}catch{/* Ignore malformed event; stream reconnects independently. */}};
    const progress=(event:MessageEvent<string>)=>{try{
      const payload=JSON.parse(event.data) as {bookmark:Bookmark|null;units:Unit[]};
      const previous=bookmarkRef.current;bookmarkRef.current=payload.bookmark;latestProgress=payload;
      setData(old=>old?{...old,bookmark:payload.bookmark,units:payload.units}:old);
      if(followRef.current&&payload.bookmark?.unit&&(previous?.unit!==payload.bookmark.unit||previous?.anchor!==payload.bookmark.anchor))navigate(payload.bookmark.unit);
    }catch{/* A malformed event must not replace the current lesson. */}};
    const attempts=(event:MessageEvent<string>)=>{try{const payload=JSON.parse(event.data) as {units:string[]};if(Array.isArray(payload.units))setAttemptRevision(old=>{const next={...old};for(const id of payload.units)if(typeof id==='string')next[id]=(next[id]??0)+1;return next;});}catch{/* Ignore malformed snapshots. */}};
    events.addEventListener('attempts',attempts as EventListener);events.addEventListener('lesson',lesson as EventListener);events.addEventListener('progress',progress as EventListener);events.addEventListener('ping',()=>setConnected(true));
    return ()=>{controller?.abort();events.close();};
  },[]);
  // Claude can change the course itself (its teaching mode, for one); progress events only carry units and the bookmark.
  useEffect(()=>{
    const reload=()=>void getJson<CourseData>('api/course').then(value=>setData(old=>old?{...old,course:value.course}:old)).catch(()=>{/* Keep what is shown. */});
    window.addEventListener(CHANGED_EVENT,reload);return ()=>window.removeEventListener(CHANGED_EVENT,reload);
  },[]);
  // The sidebar sits outside the course page; it offers the same formula keys as the answer boxes.
  const keys=data?.course.math_keys;
  useEffect(()=>{setCourseKeys(keys);},[keys]);
  useEffect(()=>()=>setCourseKeys(null),[]);
  const unit=unitFromHash(hash);
  function toggleFollow(){const next=!follow;setFollow(next);if(next&&data?.bookmark?.unit)navigate(data.bookmark.unit);}
  const materials=[...(data?.course.materials??[]),...cited.filter(sid=>!data?.course.materials.some(m=>m.id===sid)).map(id=>({id,title:id}))];
  const picker=<label className="unit-picker"><span className="sr-only">单元</span><select value={unit??''} onChange={e=>{if(e.target.value)navigate(e.target.value);}}><option value="" disabled>选择单元</option>{data?.units.map(u=><option key={u.id} value={u.id} disabled={!u.has_lesson}>{u.title}</option>)}</select></label>;
  const course=<span className="crumb-course"><a href="#/outline" title={`${data?.course.title??'课程'}目录`} aria-label={`${data?.course.title??'课程'}目录`}><Icon name="list"/><span>{data?.course.title??'课程'}</span></a><span className={`connection ${connected?'online':''}`} role="status" aria-label={connected?'实时连接已建立':'连接中，将自动重连'} title={connected?undefined:'连接中，将自动重连'}/></span>;
  return <div className={paneOpen?'course-app source-open':'course-app'} style={{'--pane-width':`${paneWidth}px`} as React.CSSProperties}>
    <DeskHeader ref={header} trail={[course,unit?picker:<span aria-current="page">{data?.course.kind==='track'?'支线':'目录'}</span>]} actions={<>
      <button className={`follow-toggle ${follow?'enabled':''}`} aria-pressed={follow} onClick={toggleFollow} title="随授课进度翻页" aria-label="跟随"><Icon name="follow"/><span>跟随</span></button>
      <button title="原书" aria-label="原书" aria-pressed={paneOpen} disabled={!materials.length&&!citation} onClick={()=>{setCitation(null);setPaneOpen(old=>!old);}}><Icon name="book"/><span>原书</span></button>
      <a href="/#/graph" title="知识图谱" aria-label="图谱"><Icon name="graph"/><span>图谱</span></a>
    </>}/>
    <div className="course-content"><main>{error?<div className="empty-state" role="alert">课程加载失败：{error}<p><button onClick={()=>window.location.reload()}>重新加载</button></p></div>:!data?<p className="empty-state">正在打开课程…</p>:<LessonContext value={{unit:unit??'',openCite}}>{unit?<><LessonView key={unit} unit={unit} revision={revision[unit]??0} attemptRevision={attemptRevision[unit]??0} follow={follow} bookmark={data.bookmark}/><LessonContinue data={data} unit={unit}/><UnitPager units={data.units} unit={unit} track={data.course.kind==='track'}/></>:<OutlineView units={data.units} course={data.course}/>}</LessonContext>}</main></div>
    {paneOpen&&<PagePanel citation={citation} materials={materials} width={paneWidth} onWidth={width=>setPaneWidth(clampPaneWidth(width,room()))} headerHeight={headerHeight} onClose={closePanel}/>}
  </div>;
}
