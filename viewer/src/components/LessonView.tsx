import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { getJson } from '../lib/api';
import { headingId, nodeHref } from '../lib/markdown';
import { AttemptsContext } from '../lib/attempts';
import type { Attempts, Bookmark, Lesson } from '../lib/types';
import { Markdown } from './Markdown';
export function LessonView({unit,revision,follow,bookmark,attemptRevision=0}:{unit:string;revision:number;follow:boolean;bookmark:Bookmark|null;attemptRevision?:number}) {
  const [lesson,setLesson]=useState<Lesson|null>(null),[error,setError]=useState(''),[loading,setLoading]=useState(true);
  const [attempts,setAttempts]=useState<Attempts>({items:{}}),[attemptsReady,setAttemptsReady]=useState(false),[attemptError,setAttemptError]=useState('');
  useEffect(()=>{
    const controller=new AbortController();
    void getJson<Attempts>(`api/attempts/${encodeURIComponent(unit)}`,controller.signal).then(value=>{if(!controller.signal.aborted){setAttempts(value);setAttemptError('');}}).catch(e=>{if(!controller.signal.aborted)setAttemptError(`历史作答暂时无法加载：${(e as Error).message}`);}).finally(()=>{if(!controller.signal.aborted)setAttemptsReady(true);});
    return ()=>controller.abort();
  },[unit,revision,attemptRevision]);
  const scroll=useRef<number|null>(null),followed=useRef('');
  const followRef=useRef(follow);followRef.current=follow;
  useLayoutEffect(()=>{window.scrollTo(0,0);},[unit]);
  useEffect(()=>{
    const controller=new AbortController();setLoading(true);
    void getJson<Lesson>(`api/lesson/${encodeURIComponent(unit)}`,controller.signal).then(data=>{if(controller.signal.aborted)return;scroll.current=followRef.current?null:window.scrollY;setLesson(data);setError('');}).catch(e=>{if(!controller.signal.aborted)setError((e as Error).message);}).finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[unit,revision]);
  useLayoutEffect(()=>{
    if(follow)scroll.current=null;else followed.current='';
    if(!lesson)return;
    const frame=requestAnimationFrame(()=>{
      // Go to the bookmark once, when it moves or its section appears: sections saved later must not pull the reader back.
      const anchor=follow&&bookmark?.unit===unit&&bookmark.anchor||'',target=anchor&&anchor!==followed.current?document.getElementById(headingId(anchor)):null;
      if(target) {followed.current=anchor;target.scrollIntoView({behavior:window.matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth',block:'start'});}
      else if(scroll.current!==null){window.scrollTo(0,scroll.current);scroll.current=null;}
    });return ()=>cancelAnimationFrame(frame);
  },[lesson,follow,bookmark?.anchor,bookmark?.unit,unit]);
  return <article className="lesson" aria-busy={loading}>{error&&<p className="load-warning" role="status">{lesson?'更新暂时失败，仍显示上次课文。':'课文暂时无法加载。'} {error}</p>}{attemptError&&<p className="load-warning" role="status">{attemptError}</p>}{lesson?<AttemptsContext value={{...attempts,ready:attemptsReady}}><Markdown text={lesson.md}/>{!!lesson.notes?.length&&<nav className="lesson-notes" aria-label="本节笔记"><strong>本节笔记</strong>{lesson.notes.map(n=><a key={n.id} href={nodeHref(n.id)}>{n.title}</a>)}</nav>}</AttemptsContext>:<div className="empty-state">{loading?'正在打开课文…':'这个单元还没有可阅读的课文。'}{!loading&&<p><a href="#/outline">回到课程目录</a></p>}</div>}</article>;
}
