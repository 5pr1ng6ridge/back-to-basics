import { useEffect, useState } from 'react';
import { teachingApi, type CourseTeaching } from '../lib/teaching';
// How this course is taught; Claude reads the choice with the next message.
export function ModePicker({course,teaching}:{course:string;teaching:CourseTeaching}) {
  const [mode,setMode]=useState(teaching.mode),[error,setError]=useState('');
  useEffect(()=>setMode(teaching.mode),[teaching.mode]);
  async function change(next:string) {
    const before=mode;setMode(next);setError('');
    try {await teachingApi.course(course,next);} catch(e) {setMode(before);setError((e as Error).message);}
  }
  return <span className="mode-picker"><label>授课模式<select value={mode} onChange={event=>void change(event.target.value)} title={teaching.modes.find(m=>m.id===mode)?.hint}>
    {teaching.modes.map(m=><option key={m.id} value={m.id}>{m.name}</option>)}</select></label>{error&&<span className="error" role="alert">{error}</span>}</span>;
}
