import { useId, useLayoutEffect, useRef } from 'react';
import { Markdown } from '../components/Markdown';
import { answerPreview, applySnippet, type Snippet } from '../lib/mathinput';
import type { Choice } from '../lib/types';
import { MathText } from './Shared';
const SNIPPETS:Snippet[]=[
  {label:'分式',tex:'\\frac{a}{b}',insert:'\\frac{#}{#}'},
  {label:'上标',tex:'x^{n}',insert:'^{#}'},
  {label:'下标',tex:'x_{i}',insert:'_{#}'},
  {label:'根号',tex:'\\sqrt{x}',insert:'\\sqrt{#}'},
  {label:'向量（粗体）',tex:'\\boldsymbol{v}',insert:'\\boldsymbol{#}'},
  {label:'长度（范数）',tex:'\\|\\boldsymbol{v}\\|',insert:'\\|#\\|'},
  {label:'2×2 矩阵',tex:'\\left[\\begin{smallmatrix}a&b\\\\c&d\\end{smallmatrix}\\right]',insert:'\\begin{bmatrix} # & # \\\\ # & # \\end{bmatrix}'},
  {label:'乘号',tex:'\\cdot',insert:'\\cdot '},
  {label:'θ',tex:'\\theta',insert:'\\theta '},
  {label:'小于等于',tex:'\\le',insert:'\\le '},
  {label:'不等于',tex:'\\ne',insert:'\\ne '},
  {label:'无穷',tex:'\\infty',insert:'\\infty '},
  {label:'推出',tex:'\\Rightarrow',insert:'\\Rightarrow '},
];
const INLINE='$#$';
// Buttons cancel mousedown so focus and the selection stay in the textarea.
function MathToolbar({onInsert,disabled}:{onInsert:(insert:string)=>void;disabled?:boolean}) {
  const button=(label:string,insert:string,content:React.ReactNode,title=label)=><button key={label} type="button" aria-label={label} title={title} disabled={disabled} onMouseDown={e=>e.preventDefault()} onClick={()=>onInsert(insert)}>{content}</button>;
  return <div className="math-toolbar" role="toolbar" aria-label="公式工具">
    {button('行内公式',INLINE,<span className="math-delim">$…$</span>,'行内公式 $…$（Ctrl+M）')}
    {button('独立公式','\n$$\n#\n$$\n',<span className="math-delim">$$</span>,'独立成行的公式 $$…$$')}
    <span className="toolbar-gap" aria-hidden="true"/>
    {SNIPPETS.map(s=>button(s.label,s.insert,<MathText tex={s.tex}/>))}
  </div>;
}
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
  const id=useId(),field=useRef<HTMLTextAreaElement>(null),caret=useRef<number|null>(null);
  useLayoutEffect(()=>{
    const element=field.current;
    if(caret.current===null||!element)return;
    element.focus();element.setSelectionRange(caret.current,caret.current);caret.current=null;
  },[text]);
  if(kind==='mcq') return <fieldset className="choices" disabled={disabled}><legend className="sr-only">选择答案</legend>{choices?.map(choice=><label key={choice.id}><input type={multi?'checkbox':'radio'} name={id} value={choice.id} checked={selected.includes(choice.id)} onChange={()=>setSelected(multi?(selected.includes(choice.id)?selected.filter(v=>v!==choice.id):[...selected,choice.id]):[choice.id])}/><div><Markdown text={choice.text}/></div></label>)}</fieldset>;
  const hint=placeholder??HINTS[kind]??HINTS.text;
  function insert(snippet:string) {
    const element=field.current;if(!element)return;
    const result=applySnippet(text,element.selectionStart,element.selectionEnd,snippet);
    caret.current=result.caret;setText(result.text);
  }
  const area=kind==='matrix'||kind==='text';
  return <div className="answer-input">
    {kind==='text'&&<MathToolbar onInsert={insert} disabled={disabled}/>}
    {area?<textarea ref={field} aria-label="你的答案" rows={kind==='matrix'?3:4} value={text} onChange={e=>setText(e.target.value)} placeholder={hint} disabled={disabled} spellCheck={false} onKeyDown={e=>{if(kind==='text'&&(e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='m'){e.preventDefault();insert(INLINE);}}}/>:<input type="text" aria-label="你的答案" value={text} onChange={e=>setText(e.target.value)} placeholder={hint} disabled={disabled} autoComplete="off" spellCheck={false}/>}
    <AnswerPreview kind={kind} text={text}/>
  </div>;
}
