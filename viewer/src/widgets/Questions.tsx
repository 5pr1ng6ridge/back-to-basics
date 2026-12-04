import { useContext, useEffect, useRef, useState } from 'react';
import { LessonContext, Markdown } from '../components/Markdown';
import { attempt } from '../lib/api';
import { answerToSelection, answerToText, parseAnswer } from '../lib/answers';
import { useSavedAttempt } from '../lib/attempts';
import { useUnsent } from '../lib/unsent';
import type { AttemptEntry, Predict, Quiz, Verdict } from '../lib/types';
import { Card, SubmissionMeta, VerdictView } from './Shared';
import { AnswerInput } from './MathInput';
export function Question({data,predict=false}:{data:Predict|Quiz;predict?:boolean}) {
  const {unit}=useContext(LessonContext);
  const {saved,ready}=useSavedAttempt(data.id);
  const initialized=useRef(false),edited=useRef(false);
  const [text,setText]=useState(''),[selected,setSelected]=useState<string[]>([]);
  const [committed,setCommitted]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const [unsent,setUnsent]=useState(false);
  const [result,setResult]=useState<Verdict|null>(null),[meta,setMeta]=useState<AttemptEntry|null>(null);
  useEffect(()=>{
    if(!ready||initialized.current)return;
    initialized.current=true;
    if(saved&&!edited.current){setText(answerToText(data.kind,saved.answer));setSelected(answerToSelection(saved.answer));if(predict)setCommitted(true);}
  },[ready,saved,data.kind,predict]);
  useEffect(()=>{if(saved){setResult(saved);setMeta(saved);}},[saved]);
  async function submit():Promise<boolean> {
    if(busy||!ready)return false;
    let answer:unknown;
    try {answer=parseAnswer(data.kind,text,selected,'multi' in data&&data.multi);} catch(e){setError((e as Error).message);return false;}
    if(predict)setCommitted(true);
    setBusy(true);setError('');
    try {
      const value=await attempt(unit,data.id,predict?'predict':data.kind,answer);
      setUnsent(false);setResult(value);setMeta(old=>({...value,answer,at:new Date().toISOString(),count:(old?.count??0)+1,reviewed:false}));return true;
    }catch(e){setError((e as Error).message);return false;}finally{setBusy(false);}
  }
  useUnsent(unsent&&(data.kind==='mcq'?selected.length>0:!!text.trim()),submit);
  const locked=predict&&committed;
  return <Card label={predict?'预测':'自测'}><Markdown text={data.prompt}/><form onSubmit={e=>{e.preventDefault();void submit();}}>
    <AnswerInput kind={data.kind} choices={data.choices} multi={'multi' in data&&data.multi} placeholder={'placeholder' in data?data.placeholder:undefined} text={text} setText={v=>{edited.current=true;setUnsent(true);setText(v);}} selected={selected} setSelected={v=>{edited.current=true;setUnsent(true);setSelected(v);}} disabled={!ready||locked||busy}/>
    <div className="actions"><button className="primary" disabled={!ready||busy||(locked&&!!result)} type="submit">{busy?'提交中…':locked&&!result?'重试提交':predict?'提交预测':'检查'}</button></div>
  </form>{error&&<p className="error" role="alert">{error}</p>}{result&&<VerdictView value={result} predict={predict}/>}<SubmissionMeta entry={meta}/>{locked&&'reveal' in data&&<div className="reveal"><Markdown text={data.reveal}/></div>}</Card>;
}
