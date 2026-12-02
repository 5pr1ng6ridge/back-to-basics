import type { ReactNode } from 'react';
import katex from 'katex';
import type { AttemptEntry, Verdict } from '../lib/types';
import { InlineMarkdown } from '../components/Markdown';
export function MathText({tex,display=false}:{tex:string;display?:boolean}) {return <span dangerouslySetInnerHTML={{__html:katex.renderToString(tex,{displayMode:display,throwOnError:false,strict:'ignore'})}}/>;}
export function Card({label,title,children}:{label:string;title?:string;children:ReactNode}) {return <section className="widget-card"><header className="widget-heading"><span>{label}</span>{title&&<strong><InlineMarkdown text={title}/></strong>}</header>{children}</section>;}
export function VerdictView({value,predict=false}:{value:Verdict;predict?:boolean}) {
  const labels={correct:'正确',incorrect:'再想一想',partial:'部分正确',pending:predict?'已记录':'已提交，等导师在对话里看'};
  return <div className={`verdict verdict-${value.verdict}`} role="status"><strong>{labels[value.verdict]}</strong>{value.detail&&<p>{value.detail}</p>}</div>;
}
export function SubmissionMeta({entry}:{entry:Pick<AttemptEntry,'count'|'at'|'reviewed'|'from_chat'>|null}) {
  if(!entry)return null;
  const date=new Date(entry.at);
  return <p className="submission-meta muted">{entry.reviewed&&<strong>导师审阅 · </strong>}{entry.from_chat?'在对话里作答':`已提交 ${entry.count} 次`}{Number.isNaN(date.valueOf())?null:<> · <time dateTime={entry.at}>{date.toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'})}</time></>}</p>;
}
