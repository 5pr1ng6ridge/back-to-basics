import type { ReactNode } from 'react';
import type { CourseData, Unit } from '../lib/types';
import { askClaude } from '../lib/ask';
import { ModePicker } from './ModePicker';
import { originHref, originLabel, trackStatusLabel } from '../lib/tracks';
const states={done:'已完成',active:'学习中',ready:'待学习',locked:'未解锁'};
const marks={done:'✓',active:'●',ready:'',locked:''};
// Course units without a lesson look unavailable; a track's later stations are simply not written yet.
function Row({unit,label=unit.title,planned=false,action}:{unit:Unit;label?:ReactNode;planned?:boolean;action?:ReactNode}) {
  return <li className={`unit-${unit.state}`}>{unit.has_lesson?<a href={`#/lesson/${encodeURIComponent(unit.id)}`}><span>{label}</span>{unit.state==='active'?<span className="status-chip status-placed">继续</span>:<i className="unit-mark" role="img" aria-label={states[unit.state]}>{marks[unit.state]}</i>}</a>
    :<div aria-disabled={planned?undefined:true} className={planned?'planned':undefined}><span>{label}</span>{action??<i className="unit-mark" role="img" aria-label={`${states[unit.state]}，还没有讲义`}/>}</div>}</li>;
}
// A 支线 reads as a numbered path: goal and starting point on top, stations in order, a way to add the next one.
function TrackOutline({units,course}:{units:Unit[];course:CourseData['course']}) {
  const status=course.status??'active';
  // The next station nobody has written yet can be started from here; the sidebar opens with the request, unsent.
  const next=units.findIndex(u=>!u.has_lesson&&u.state!=='done');
  return <article className="outline track-outline">
    <p className="track-kicker"><span className="kind-tag">支线</span>{status!=='active'&&<span className="status-chip">{trackStatusLabel[status]}</span>}</p>
    <h1>{course.title}</h1>
    {course.goal&&<p className="track-goal">{course.goal}</p>}
    {course.origin&&<p className="track-origin">从 <a href={originHref(course.origin)}>{originLabel(course.origin)}</a>出发</p>}
    {course.origin?.quote&&<blockquote className="track-quote">{course.origin.quote}</blockquote>}
    {course.teaching&&<ModePicker course={course.id} teaching={course.teaching}/>}
    <ul className="stations">{units.map((unit,i)=><Row key={unit.id} unit={unit} label={<><b className="station-no">{i+1}</b>{unit.title}</>} planned
      action={i===next&&status==='active'?<button type="button" className="quiet" onClick={()=>askClaude(`开始支线「${course.title}」第 ${i+1} 站「${unit.title}」。`)}>开始</button>:undefined}/>)}</ul>
    <p className="track-actions"><button type="button" className="quiet" onClick={()=>askClaude(`给支线「${course.title}」加一站：`)}>加一站</button></p>
  </article>;
}
export function OutlineView({units,course}:{units:Unit[];course?:CourseData['course']}) {
  if(course?.kind==='track')return <TrackOutline units={units} course={course}/>;
  const chapters=new Map<string,Unit[]>();
  for(const unit of units){const chapter=unit.chapter||'课程';chapters.set(chapter,[...chapters.get(chapter)??[],unit]);}
  return <article className="outline"><h1>课程目录</h1>{course?.teaching&&<ModePicker course={course.id} teaching={course.teaching}/>}{[...chapters].map(([chapter,items])=><section key={chapter}><h2>{chapter}</h2><ul>{items.map(unit=><Row key={unit.id} unit={unit}/>)}</ul></section>)}</article>;
}
