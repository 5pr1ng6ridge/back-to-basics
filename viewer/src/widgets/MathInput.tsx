import { useId, useRef } from 'react';
import { Markdown } from '../components/Markdown';
import { answerPreview } from '../lib/mathinput';
import { INLINE, useMathKeys } from '../lib/mathkeys';
import { DockedMathBar, MathBar, useCoarsePointer, useFocused, useSnippetInsert } from '../components/MathKeys';
import type { Choice } from '../lib/types';
import { MathText } from './Shared';
function AnswerPreview({kind,text}:{kind:string;text:string}) {
  if(kind==='text')return text.includes('$')?<div className="answer-preview"><span>预览</span><Markdown text={text}/></div>:null;
  const preview=answerPreview(kind,text);
  // "0" or "x" preview as themselves; only show what adds information.
  if(!preview||'tex' in preview&&preview.tex===text.trim())return null;
  return <div className="answer-preview"><span>预览</span>{'tex' in preview?<MathText tex={preview.tex} display/>:<p className="preview-error">{preview.error}</p>}</div>;
}
const HINTS:Record<string,string>={numeric:'如 3/2、sqrt(2)、-0.5，也可写 LaTeX',vector:'例如：1, -2',matrix:'每行一行，分量以空格或逗号分隔',expr:'如 x^2-1、sqrt(x)/2，也可写 LaTeX',text:'写下你的答案；公式写在 $…$ 里（Ctrl+M）'};
interface AnswerProps {kind:string;choices?:Choice[];multi?:boolean;placeholder?:string;text:string;setText:(value:string)=>void;selected:string[];setSelected:(value:string[])=>void;disabled?:boolean}
export function AnswerInput({kind,choices,multi,placeholder,text,setText,selected,setSelected,disabled}:AnswerProps) {
  const id=useId(),field=useRef<HTMLTextAreaElement>(null),insert=useSnippetInsert(text,setText,field);
  const keys=useMathKeys(),coarse=useCoarsePointer(),focus=useFocused();
  if(kind==='mcq') return <fieldset className="choices" disabled={disabled}><legend className="sr-only">选择答案</legend>{choices?.map(choice=><label key={choice.id}><input type={multi?'checkbox':'radio'} name={id} value={choice.id} checked={selected.includes(choice.id)} onChange={()=>setSelected(multi?(selected.includes(choice.id)?selected.filter(v=>v!==choice.id):[...selected,choice.id]):[choice.id])}/><div><Markdown text={choice.text}/></div></label>)}</fieldset>;
  const hint=placeholder??HINTS[kind]??HINTS.text;
  const area=kind==='matrix'||kind==='text';
  return <div className="answer-input">
    {kind==='text'&&!coarse&&<MathBar keys={keys} onInsert={insert} disabled={disabled}/>}
    {kind==='text'&&coarse&&focus.focused&&!disabled&&<DockedMathBar keys={keys} onInsert={insert}/>}
    {area?<textarea ref={field} aria-label="你的答案" rows={kind==='matrix'?3:4} value={text} onChange={e=>setText(e.target.value)} placeholder={hint} disabled={disabled} spellCheck={false} onFocus={focus.onFocus} onBlur={focus.onBlur} onKeyDown={e=>{if(kind==='text'&&(e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='m'){e.preventDefault();insert(INLINE);}}}/>:<input type="text" aria-label="你的答案" value={text} onChange={e=>setText(e.target.value)} placeholder={hint} disabled={disabled} autoComplete="off" spellCheck={false}/>}
    <AnswerPreview kind={kind} text={text}/>
  </div>;
}
