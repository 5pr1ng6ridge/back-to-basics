import { useEffect, useState } from 'react';
import { getJson } from '../lib/api';
import type { Courses, CourseSummary } from '../lib/types';
export function courseHref(id:string,unit?:string) {return `/c/${encodeURIComponent(id)}/${unit?`#/lesson/${encodeURIComponent(unit)}`:'#/outline'}`;}
export function legacyDestination(data:Courses,hash:string):string|null {
  return data.last&&(/^#\/lesson\/[^/]+$/.test(hash)||hash==='#/outline')?`/c/${encodeURIComponent(data.last)}/${hash}`:null;
}
function CourseRow({course}:{course:CourseSummary}) {
  const unit=course.bookmark?.unit??course.next_ready?.id;
  return <section className="home-course"><h2>{course.title}</h2><p className="muted">已完成 {course.units_done} / {course.units_total} 个单元{course.pending>0&&` · ${course.pending} 份作答待审阅`}</p>{course.bookmark?<p>上次学到：{course.bookmark.anchor??course.bookmark.unit}{course.bookmark.note&&<span className="muted">（{course.bookmark.note}）</span>}</p>:course.next_ready&&<p>下一单元：{course.next_ready.title}</p>}<div className="home-links">{unit&&<a href={courseHref(course.id,unit)}>继续学习</a>}<a href={courseHref(course.id)}>课程目录</a></div></section>;
}
const replaceLocation=(url:string)=>window.location.replace(url);
export function HomeView({replace=replaceLocation}:{replace?:(url:string)=>void}) {
  const [data,setData]=useState<Courses|null>(null),[error,setError]=useState('');
  useEffect(()=>{
    const controller=new AbortController();
    void getJson<Courses>('/api/courses',controller.signal).then(value=>{if(controller.signal.aborted)return;const target=legacyDestination(value,window.location.hash);if(target)replace(target);setData(value);}).catch(e=>{if(!controller.signal.aborted)setError((e as Error).message);});
    return ()=>controller.abort();
  },[replace]);
  return <><header className="app-header"><strong>学习书桌</strong><span className="muted">全部课程</span></header><main className="home"><h1>继续你的学习</h1>{error?<p role="alert" className="load-warning">课程加载失败：{error} <button onClick={()=>window.location.reload()}>重新加载</button></p>:!data?<p className="empty-state">正在整理课程…</p>:<><p className="home-review muted">{data.due>0?`有 ${data.due} 项复习到期，可在学习对话中开始复习。`:'目前没有到期的复习。'}</p><div className="home-courses">{data.courses.filter(c=>c.kind!=='explore').map(c=><CourseRow key={c.id} course={c}/>)}{!data.courses.some(c=>c.kind!=='explore')&&<p className="empty-state">还没有课程。在学习对话中添加教材并创建课程。</p>}</div><section className="home-explore"><h2>自由探索</h2><p className="muted">{data.questions_open} 个待探索的问题</p>{data.courses.filter(c=>c.kind==='explore').map(c=><div key={c.id}>{c.recent.length?<ul>{c.recent.map(topic=><li key={topic.id}><a href={courseHref(c.id,topic.id)}>{topic.title}</a></li>)}</ul>:<p>在学习对话中提出问题，探索记录会出现在这里。</p>}<a href={courseHref(c.id)}>探索目录</a></div>)}</section></>}</main></>;
}
