import { useCallback, useContext, useEffect, useState } from 'react';
import { ApiError } from '../lib/chat';
import { DeskChatContext } from '../lib/deskChat';
import { teachingApi, type TeachingSettings } from '../lib/teaching';
import { DeskHeader } from './DeskHeader';
import { MathKeysEditor } from './MathKeysEditor';
import { getJson } from '../lib/api';
import type { Courses } from '../lib/types';

const MAIN='main',NEW='new',KEYS='keys:';
interface Draft {name:string;hint:string;prompt:string}
// What the server has for the selected entry; a new mode starts empty.
function savedDraft(data:TeachingSettings,id:string):Draft {
  if(id===MAIN)return {name:'',hint:'',prompt:data.main.text};
  const mode=data.modes.find(m=>m.id===id);
  return {name:mode?.name??'',hint:mode?.hint??'',prompt:mode?.prompt??''};
}
const same=(a:Draft,b:Draft)=>a.name===b.name&&a.hint===b.hint&&a.prompt===b.prompt;

export function SettingsView() {
  const desk=useContext(DeskChatContext);
  const [data,setData]=useState<TeachingSettings|null>(null),[failure,setFailure]=useState<{text:string;pair:boolean}|null>(null);
  const [at,setAt]=useState(MAIN),[drafts,setDrafts]=useState<Record<string,Draft>>({}),[busy,setBusy]=useState(false),[error,setError]=useState(''),[done,setDone]=useState(''),[confirm,setConfirm]=useState(false);
  const load=useCallback(()=>{void teachingApi.get().then(value=>{setData(value);setFailure(null);}).catch(e=>setFailure({text:(e as Error).message,pair:e instanceof ApiError&&e.pair}));},[]);
  useEffect(load,[load]);
  const [courses,setCourses]=useState<{id:string;title:string}[]>([]);
  useEffect(()=>{void getJson<Courses>('/api/courses').then(value=>setCourses(value.courses.map(c=>({id:c.id,title:c.title})))).catch(()=>{/* The prompts stay editable without the course list. */});},[]);
  useEffect(()=>{setConfirm(false);setError('');setDone('');},[at]);
  useEffect(()=>{if(!confirm)return;const timer=setTimeout(()=>setConfirm(false),4000);return ()=>clearTimeout(timer);},[confirm]);
  const dirty=(id:string)=>!!data&&!!drafts[id]&&!same(drafts[id],savedDraft(data,id)),unsaved=Object.keys(drafts).some(dirty);
  useEffect(()=>{
    if(!unsaved)return;
    const leave=(event:BeforeUnloadEvent)=>event.preventDefault();
    window.addEventListener('beforeunload',leave);return ()=>window.removeEventListener('beforeunload',leave);
  },[unsaved]);
  const header=<DeskHeader trail={[<span key="here" aria-current="page">设置</span>]}/>;
  if(!data)return <>{header}<main className="settings">{failure?<div className="empty-state" role="alert"><p>{failure.pair?'这台设备还没配对，配对后才能改设置。':`设置没能打开：${failure.text}`}</p>
    <p>{failure.pair&&<button type="button" className="primary" onClick={desk.show}>去配对</button>} <button type="button" onClick={load}>重试</button></p></div>:<p className="empty-state">正在打开设置…</p>}</main></>;
  const keyCourse=at.startsWith(KEYS)?courses.find(c=>KEYS+c.id===at):undefined;
  const mode=data.modes.find(m=>m.id===at),draft=drafts[at]??savedDraft(data,at),limits=data.limits;
  const edit=(change:Partial<Draft>)=>{setDone('');setDrafts(old=>({...old,[at]:{...draft,...change}}));};
  async function run(action:()=>Promise<TeachingSettings&{saved?:string}>,message:string,next?:string) {
    const from=at;setBusy(true);setError('');setDone('');setConfirm(false);
    try {
      const value=await action();setData(value);setDrafts(old=>{const rest={...old};delete rest[from];return rest;});
      const target=next??(from===NEW?value.saved:undefined);
      if(target)setAt(target);else setDone(message);
    } catch(e) {setError((e as Error).message);}
    finally {setBusy(false);}
  }
  const save=()=>run(()=>at===MAIN?teachingApi.main(draft.prompt):teachingApi.mode({...(at===NEW?{}:{id:at}),name:draft.name.trim(),hint:draft.hint.trim(),prompt:draft.prompt}),'已保存，从下一句话起生效');
  // Restoring a default and deleting a mode both throw text away, so they ask once more.
  const restore=at===MAIN?data.main.edited:!!mode?.builtin&&mode.edited,removable=!!mode&&!mode.builtin;
  const discard=()=>{if(!confirm){setConfirm(true);return;}void run(()=>at===MAIN?teachingApi.main(null):teachingApi.remove(at),'已恢复默认',removable?data.default===at?MAIN:data.default:undefined);};
  const entry=(id:string,title:string,note?:string)=><li key={id}><button type="button" aria-current={at===id?'true':undefined} onClick={()=>setAt(id)}><span>{title}{dirty(id)&&<i className="unsaved" role="img" aria-label="有未保存的修改"/>}</span>{note&&<small>{note}</small>}</button></li>;
  return <>{header}<main className="settings">
    <h1>设置</h1>
    <div className="settings-layout">
      <nav aria-label="提示词">
        <ul>{entry(MAIN,'主提示词','所有课程都遵守')}</ul>
        <h2>授课模式</h2>
        <ul>{data.modes.map(m=>entry(m.id,m.name,m.hint))}{(at===NEW||drafts[NEW])&&entry(NEW,drafts[NEW]?.name.trim()||'新模式')}</ul>
        <button type="button" className="quiet" onClick={()=>setAt(NEW)}>新增模式</button>
        {courses.length>0&&<><h2>公式快捷栏</h2><ul>{courses.map(c=>entry(KEYS+c.id,c.title))}</ul></>}
        <label className="default-mode">默认模式<select value={data.default} disabled={busy} onChange={event=>{const id=event.target.value;setError('');void teachingApi.setDefault(id).then(setData).catch(e=>setError((e as Error).message));}}>{data.modes.map(m=><option key={m.id} value={m.id}>{m.name}</option>)}</select></label>
      </nav>
      {keyCourse?<MathKeysEditor key={keyCourse.id} course={keyCourse}/>:<form className="settings-editor" onSubmit={event=>{event.preventDefault();void save();}}>
        {at!==MAIN&&<div className="settings-names"><label>名称<input value={draft.name} maxLength={limits.name} onChange={event=>edit({name:event.target.value})}/></label>
          <label>一句话说明<input value={draft.hint} maxLength={limits.hint} onChange={event=>edit({hint:event.target.value})}/></label></div>}
        <label>{at===MAIN?'主提示词':'提示词'}<textarea value={draft.prompt} maxLength={at===MAIN?limits.main:limits.prompt} spellCheck={false} onChange={event=>edit({prompt:event.target.value})}/></label>
        <div className="settings-actions">
          <button type="submit" className="primary" disabled={busy||!draft.prompt.trim()||(at!==MAIN&&!draft.name.trim())||!(at===NEW||dirty(at))}>保存</button>
          {dirty(at)&&<button type="button" disabled={busy} onClick={()=>setDrafts(old=>{const rest={...old};delete rest[at];return rest;})}>放弃修改</button>}
          {(restore||removable)&&<button type="button" className="quiet" disabled={busy} onClick={discard}>{removable?confirm?'确认删除？':'删除':confirm?'确认恢复默认？':'恢复默认'}</button>}
          {done&&<span className="muted" role="status">{done}</span>}
        </div>
        {error&&<p className="error" role="alert">{error}</p>}
      </form>}
    </div>
  </main></>;
}
