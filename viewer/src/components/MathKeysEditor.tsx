import { useCallback, useEffect, useState } from 'react';
import { getJson } from '../lib/api';
import { askClaude } from '../lib/ask';
import { DEFAULT_KEYS, keyDisplay, keyFromTyped, keyTitle, type MathKey } from '../lib/mathkeys';
import { teachingApi } from '../lib/teaching';
import type { CourseData } from '../lib/types';
import { MathText } from '../widgets/Shared';
import { Icon } from './Icon';

const MAX=24;
const same=(a:MathKey[],b:MathKey[])=>JSON.stringify(a)===JSON.stringify(b);
// One course's formula shortcut keys: remove, add, put back the general set, or let Claude pick them from the course.
export function MathKeysEditor({course}:{course:{id:string;title:string}}) {
  const [saved,setSaved]=useState<MathKey[]|null|undefined>(undefined),[keys,setKeys]=useState<MathKey[]>([]);
  const [tex,setTex]=useState(''),[label,setLabel]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState(''),[done,setDone]=useState('');
  const load=useCallback(()=>{void getJson<CourseData>(`/c/${encodeURIComponent(course.id)}/api/course`).then(value=>{
    const current=value.course.math_keys??null;setSaved(current);setKeys(current??DEFAULT_KEYS);setError('');
  }).catch(e=>setError((e as Error).message));},[course.id]);
  useEffect(load,[load]);
  if(saved===undefined)return <div className="settings-editor">{error?<p className="error" role="alert">{error}</p>:<p className="muted">正在读取…</p>}</div>;
  const dirty=!same(keys,saved??DEFAULT_KEYS),typed=keyFromTyped(tex);
  const change=(next:MathKey[])=>{setKeys(next);setDone('');setError('');};
  function add() {
    if(!typed||keys.length>=MAX)return;
    change([...keys,label.trim()?{...typed,label:label.trim()}:typed]);setTex('');setLabel('');
  }
  async function save(next:MathKey[]|null,message:string) {
    setBusy(true);setError('');setDone('');
    try {
      const value=await teachingApi.keys(course.id,next&&!same(next,DEFAULT_KEYS)?next:null);
      setSaved(value.math_keys);setKeys(value.math_keys??DEFAULT_KEYS);setDone(message);
    } catch(e) {setError((e as Error).message);}
    finally {setBusy(false);}
  }
  return <form className="settings-editor keys-editor" onSubmit={event=>{event.preventDefault();void save(keys,'已保存，刷新课程页后生效');}}>
    <p className="muted">{saved?`「${course.title}」的快捷栏`:`「${course.title}」现在用通用快捷栏`}，答题框和侧栏消息框里都能用。</p>
    <ul className="key-list">{keys.map((key,i)=><li key={`${i}-${key.tex}`}>
      <span className="key-face"><MathText tex={keyDisplay(key)}/></span><small title={key.insert??key.tex}>{key.label??''}</small>
      <button type="button" aria-label={`移除 ${keyTitle(key)}`} title="移除" disabled={busy} onClick={()=>change(keys.filter((_,j)=>j!==i))}><Icon name="close" size={15}/></button>
    </li>)}</ul>
    <div className="key-add">
      <input aria-label="新快捷键的 LaTeX" placeholder="LaTeX，# 表示空位，如 \frac{#}{#}" value={tex} spellCheck={false} onChange={event=>setTex(event.target.value)} onKeyDown={event=>{if(event.key==='Enter'){event.preventDefault();add();}}}/>
      <input aria-label="新快捷键的名称" placeholder="名称（可选）" value={label} maxLength={16} onChange={event=>setLabel(event.target.value)} onKeyDown={event=>{if(event.key==='Enter'){event.preventDefault();add();}}}/>
      <span className="key-face key-preview" aria-hidden="true">{typed&&<MathText tex={keyDisplay(typed)}/>}</span>
      <button type="button" aria-label="添加" title={keys.length>=MAX?`最多 ${MAX} 个`:'添加'} disabled={!typed||keys.length>=MAX||busy} onClick={add}><Icon name="add" size={17}/></button>
    </div>
    <div className="settings-actions">
      <button type="submit" className="primary" disabled={busy||!dirty}>保存</button>
      {dirty&&<button type="button" disabled={busy} onClick={()=>change(saved??DEFAULT_KEYS)}>放弃修改</button>}
      {saved&&<button type="button" className="quiet" disabled={busy} onClick={()=>void save(null,'已恢复通用快捷栏')}>恢复通用</button>}
      <button type="button" className="quiet" disabled={busy} onClick={()=>askClaude(`给「${course.title}」（${course.id}）配一条公式快捷栏：按这门课的内容挑最常用、手打最麻烦的记号，用 math_keys_set 保存。`)}>让 Claude 按课程挑</button>
      {done&&<span className="muted" role="status">{done}</span>}
    </div>
    {error&&<p className="error" role="alert">{error}</p>}
  </form>;
}
