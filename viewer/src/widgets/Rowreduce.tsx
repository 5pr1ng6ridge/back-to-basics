import { useContext, useEffect, useRef, useState } from 'react';
import { LessonContext } from '../components/Markdown';
import { attempt } from '../lib/api';
import { useSavedAttempt } from '../lib/attempts';
import type { AttemptEntry, Rowreduce as Data, Verdict } from '../lib/types';
import { matrixFrom, pivots, goalReached, step, undo, type RowOp, type RowState } from '../lib/rowops';
import { Fraction } from '../lib/fraction';
import { Card, MathText, SubmissionMeta, VerdictView } from './Shared';
function operationTex(op:RowOp,show:boolean):string {
  if(op.op==='swap')return `R_${op.i} \\leftrightarrow R_${op.j}`;
  if(op.op==='scale')return `R_${op.i} \\leftarrow (${op.l})R_${op.i}`;
  return `${show?`\\ell_{${op.i}${op.j}}=${op.l},\\quad `:''}R_${op.i} \\leftarrow R_${op.i}-(${op.l})R_${op.j}`;
}
export function Rowreduce({data}:{data:Data}) {
  const {unit}=useContext(LessonContext);
  const {saved,ready}=useSavedAttempt(data.id);
  const initialized=useRef(false),edited=useRef(false),userChange=useRef(false);
  const initial=()=>({matrix:matrixFrom(data.A,data.b),ops:[],history:[]});
  const [state,setState]=useState<RowState>(initial);
  const [meta,setMeta]=useState<AttemptEntry|null>(null),[fallback,setFallback]=useState(false);
  useEffect(()=>{
    if(!ready||initialized.current)return;
    initialized.current=true;
    if(!saved||edited.current)return;
    const answer=saved.answer as {ops?:RowOp[];result?:(string|number)[][]}|null;
    if(!answer||typeof answer!=='object')return;
    try {
      if(!Array.isArray(answer.ops))throw new Error('Missing operations');
      const restored=answer.ops.reduce((current,operation)=>{
        if(!['eliminate','swap','scale'].includes(operation.op))throw new Error('Invalid operation');
        return step(current,operation);
      },initial() as RowState);
      setState(restored);
    } catch {
      if(Array.isArray(answer.result))try {
        const matrix=matrixFrom(answer.result);
        if(matrix.length!==data.A.length||matrix[0].length!==data.A[0].length+(data.b?1:0))return;
        setState({matrix,ops:[],history:[]});setFallback(true);
      }catch{/* A malformed saved answer must not break the lesson. */}
    }
  },[ready,saved]);
  useEffect(()=>{if(saved){setResult(saved);setMeta(saved);}},[saved]);
  const allow=data.allow??['eliminate','swap'];
  const [op,setOp]=useState<RowOp['op']>(allow[0]??'eliminate'),[i,setI]=useState(2>data.A.length?1:2),[j,setJ]=useState(1),[l,setL]=useState('');
  const [error,setError]=useState(''),[result,setResult]=useState<Verdict|null>(null),[sendError,setSendError]=useState('');
  const done=goalReached(state.matrix,data.goal??'upper'); const wasDone=useRef(false);
  const ps=pivots(state.matrix); const last=state.ops.at(-1);
  const show=data.showMultipliers??true;
  async function send() {
    setSendError('');
    try{const answer={ops:state.ops,result:state.matrix.map(row=>row.map(String))};const value=await attempt(unit,data.id,'elimination',answer);setResult(value);setMeta(old=>({...value,answer,at:new Date().toISOString(),count:(old?.count??0)+1,reviewed:false}));}catch(e){setSendError((e as Error).message);}
  }
  useEffect(()=>{
    if(ready&&userChange.current&&done&&!wasDone.current&&data.submit)void send();
    userChange.current=false;
    wasDone.current=done;
  },[done,state,ready]);
  function apply() {
    try {
      const operation:RowOp=op==='swap'?{op,i,j}:op==='scale'?{op,i,l:Fraction.parse(l).toString()}:{op,i,j,l:Fraction.parse(l).toString()};
      const next=step(state,operation);
      edited.current=true;userChange.current=true;
      setState(next);setFallback(false);setError('');setResult(null);
    }catch(e){setError((e as Error).message);}
  }
  return <Card label="消元" title={data.title}><div className="matrix-scroll"><table className="matrix" aria-label="增广矩阵"><tbody>{state.matrix.map((row,r)=><tr key={r} className={last&&(last.i===r+1||(last.op==='swap'&&last.j===r+1))?'changed-row':''}>{row.map((value,c)=><td key={c} className={`${data.b&&c===row.length-1?'augmented ':''}${ps[r]===c?'pivot':''}`}>{value.toString()}</td>)}</tr>)}</tbody></table></div>
    <p className="hint">{data.goal==='rref'?'用行变换得到简化行阶梯形。':'选一个主元下方的元素消成 0。'} 因子可以写成分数。</p>
    {allow.length>0&&<form aria-busy={!ready} className="row-controls" onSubmit={e=>{e.preventDefault();apply();}}><label>操作<select value={op} onChange={e=>setOp(e.target.value as RowOp['op'])}>{allow.map(v=><option key={v} value={v}>{{eliminate:'消去',swap:'交换',scale:'缩放'}[v]}</option>)}</select></label><label>行 i<select aria-label="行 i" value={i} onChange={e=>setI(+e.target.value)}>{data.A.map((_,r)=><option key={r} value={r+1}>{r+1}</option>)}</select></label>{op!=='scale'&&<label>行 j<select aria-label="行 j" value={j} onChange={e=>setJ(+e.target.value)}>{data.A.map((_,r)=><option key={r} value={r+1}>{r+1}</option>)}</select></label>}{op!=='swap'&&<label>{op==='eliminate'?'ℓ':'缩放因子'}<input aria-label="行变换因子" value={l} onChange={e=>setL(e.target.value)} placeholder="自己填写"/></label>}<button type="submit" disabled={!ready}>应用</button></form>}
    <div className="actions"><button disabled={!state.ops.length} onClick={()=>{edited.current=true;setState(undo);setResult(null);setError('');}}>撤销</button><button disabled={!state.ops.length&&!fallback} onClick={()=>{edited.current=true;setFallback(false);setState(initial());setError('');setResult(null);setL('');}}>重置</button></div>
    {fallback&&<p className="hint">已恢复上次提交的结果矩阵，行变换记录不可用。</p>}{error&&<p className="error" role="alert">{error}</p>}{state.ops.length>0&&<ol className="row-history">{state.ops.map((operation,k)=><li key={k}><MathText tex={operationTex(operation,show)}/></li>)}</ol>}
    {done&&<div className="completion" role="status"><strong>完成</strong>{show&&state.ops.some(o=>o.op==='eliminate')&&<div className="multiplier-summary"><MathText tex={state.ops.filter(o=>o.op==='eliminate').map(o=>`\\ell_{${o.i}${o.j}}=${o.l}`).join(',\\quad ')}/></div>}</div>}{result&&<VerdictView value={result}/ >}<SubmissionMeta entry={meta}/>{sendError&&<p className="error" role="alert">{sendError} <button onClick={()=>void send()}>重试提交</button></p>}
  </Card>;
}
