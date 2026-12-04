import { useContext, useEffect, useState } from 'react';
import { DeskChatContext, phaseLabels } from '../lib/deskChat';
import type { Bookmark, CourseData, Unit } from '../lib/types';
import { submitUnsent } from '../lib/unsent';
import { ModePicker } from './ModePicker';

// What「继续」means at the end of this lesson. Finished lessons whose successor is already written leave it to the pager.
export function nextStep(units:Unit[],unit:string,bookmark:Bookmark|null,track=false):{label:string;text:string}|null {
  const index=units.findIndex(u=>u.id===unit),current=units[index];
  if(!current?.has_lesson)return null;
  if(current.state!=='done')return {label:'继续',text:!bookmark||bookmark.unit===unit?'继续':`继续学「${current.title}」。`};
  const next=units.slice(index+1).find(u=>u.mode!=='skip'),step=track?'站':'节';
  return next&&!next.has_lesson&&next.state!=='locked'?{label:`开始下一${step}：${next.title}`,text:`开始下一${step}「${next.title}」。`}:null;
}
// The end of the lesson: one tap and Claude goes on, reading any new answers first.
export function LessonContinue({data,unit}:{data:CourseData;unit:string}) {
  const chat=useContext(DeskChatContext),[sending,setSending]=useState(false),[told,setTold]=useState(false),[error,setError]=useState('');
  useEffect(()=>{if(chat.open)setTold(false);},[chat.open]);
  const step=nextStep(data.units,unit,data.bookmark,data.course.kind==='track');
  if(!step)return null;
  const busy=sending||chat.busy;
  async function go(text:string) {
    setSending(true);setError('');setTold(false);
    try {
      if(!await submitUnsent())throw new Error('有一道题没交上，看看那道题下面的提示。');
      await chat.tell(text);setTold(true);
    } catch(e) {setError((e as Error).message);}
    finally {setSending(false);}
  }
  return <section className="lesson-continue" aria-label="继续上课">
    <button type="button" className="primary" disabled={busy} onClick={()=>void go(step.text)}>{busy?<><span className="dots" aria-hidden="true"/>{phaseLabels[chat.phase]||'正在接通 Claude'}</>:step.label}</button>
    {!chat.open&&(told||busy)&&<button type="button" className="quiet" onClick={chat.show}>{busy?'看对话':'Claude 回复了，看对话'}</button>}
    {data.course.teaching&&<ModePicker course={data.course.id} teaching={data.course.teaching}/>}
    {error&&<p className="error" role="alert">{error}</p>}
  </section>;
}
