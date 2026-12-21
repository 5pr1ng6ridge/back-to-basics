import { Icon } from './Icon';
import { Fragment, useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { nodeHref } from '../lib/markdown';
import { kindName, statusLabel, useFocusRefresh } from '../lib/nodes';
import type { NodeDetail, NodeLink, NodeStatus } from '../lib/types';
import { askClaude } from '../lib/ask';
import { trackStatusLabel } from '../lib/tracks';
import { InlineMarkdown, Markdown } from './Markdown';
import { DeskHeader } from './DeskHeader';

const URL_PATTERN=/(https?:\/\/[^\s<>"'，。；、）]+)/g;
// The original text is shown exactly as saved; only bare web addresses become links.
function RawText({text}:{text:string}) {
  return <>{text.split(URL_PATTERN).map((part,i)=>i%2?<a key={i} href={part} target="_blank" rel="noreferrer noopener">{part}</a>:<Fragment key={i}>{part}</Fragment>)}</>;
}
// What the status chip means, on hover; the page itself stays free of explanations.
const statusTitle:Record<NodeStatus,string>={
  seed:'还没归位：下次和 Claude 对话时，它会找到领域和相关节点，并写一份理解草稿',
  placed:'AI 写的草稿：在 Obsidian 里改成你自己的话，就算发芽',
  sprout:'你改过的版本，AI 不会再覆盖',
};
function FragmentBody({node}:{node:NodeDetail}) {
  const fragment=node.fragment!,status=node.status??'seed';
  return <>
    <section><h2>原文</h2><blockquote className="fragment-raw"><RawText text={fragment.raw}/></blockquote></section>
    {fragment.draft?<section><h2>{status==='sprout'?'理解':'理解（草稿）'}</h2><Markdown text={fragment.draft}/></section>
      :status==='seed'&&<section><h2>理解</h2><p><button type="button" className="quiet" onClick={()=>askClaude(`帮我把碎片「${node.title}」归位。`)}>让 Claude 归位</button></p></section>}
    {fragment.question&&<section><h2>想一想</h2><Markdown text={fragment.question}/></section>}
  </>;
}
// The 支线 grown from this fragment, and the button that starts one (the sidebar opens with the request, unsent).
function Branches({node}:{node:NodeDetail}) {
  const branches=node.branches??[];
  return <section className="node-branches"><h2>支线{branches.length>0&&<span>{branches.length}</span>}</h2>
    {branches.length>0&&<ul>{branches.map(b=><li key={b.id}><a href={`/c/${encodeURIComponent(b.id)}/`}>{b.title}</a>
      <span className="branch-progress">{b.units_done}/{b.units_total} 站{b.status!=='active'&&` · ${trackStatusLabel[b.status]}`}</span></li>)}</ul>}
    <button type="button" className="quiet" onClick={()=>askClaude(`把碎片「${node.title}」（${node.id}）展开成一条支线。`)}>{branches.length?'再开一条支线':'展开成支线'}</button>
  </section>;
}
function LinkList({title,links}:{title:string;links:NodeLink[]}) {
  if(!links.length)return null;
  return <section><h2>{title}<span>{links.filter(link=>link.id).length}</span></h2>{<ul>{links.map((link,i)=><li key={link.id??`missing-${i}`}>
    {link.id?<a href={nodeHref(link.id)}>{link.title}</a>:<span className="missing-link" title="库里还没有这篇笔记">{link.title}（未建）</span>}
    {link.kind&&<span className="kind-tag">{kindName(link.kind)}</span>}
    {link.why&&<p><InlineMarkdown text={link.why}/></p>}
  </li>)}</ul>}</section>;
}
export function NodeView({id}:{id:string}) {
  const [node,setNode]=useState<NodeDetail|null>(null),[error,setError]=useState(''),[missing,setMissing]=useState(false);
  const controller=useRef<AbortController|null>(null);
  const load=useCallback(()=>{
    controller.current?.abort();const current=controller.current=new AbortController();
    void fetch(`/api/node/${encodeURIComponent(id)}`,{signal:current.signal}).then(async response=>{
      if(current.signal.aborted)return;
      if(response.status===404){setMissing(true);setNode(null);return;}
      const data=await response.json().catch(()=>null) as (NodeDetail&{error?:string})|null;
      if(!response.ok||!data)throw new Error(data?.error??`请求失败 (${response.status})`);
      if(!current.signal.aborted){setNode(data);setMissing(false);setError('');}
    }).catch(e=>{if(!current.signal.aborted)setError((e as Error).message);});
  },[id]);
  useEffect(()=>{load();return ()=>controller.current?.abort();},[load]);
  useFocusRefresh(load);
  useLayoutEffect(()=>{window.scrollTo(0,0);},[id]);
  useEffect(()=>{if(node)document.title=`${node.title} · 学习书桌`;},[node]);
  const obsidian=node?.vault?`obsidian://open?${new URLSearchParams({vault:node.vault,file:node.path}).toString().replaceAll('+','%20')}`:null;
  return <><DeskHeader trail={[<a href="/#/graph">图谱</a>,<span aria-current="page">{node?kindName(node.kind):'节点'}</span>]} actions={<>{obsidian&&<a href={obsidian}>Obsidian ↗</a>}<a href={`/#/graph?at=${encodeURIComponent(id)}`} title="在图谱中定位" aria-label="在图谱中定位"><Icon name="graph"/><span>在图谱中定位</span></a></>}/>
    <main className="node-main">{missing?<div className="empty-state" role="alert">找不到这个节点，可能已经改名或删除。<p><a href="/">回到书桌首页</a></p></div>
      :!node?(error?<p role="alert" className="load-warning">节点加载失败：{error} <button onClick={load}>重新加载</button></p>:<p className="empty-state">正在打开…</p>)
      :<article className="node-page">
        {error&&<p className="load-warning" role="status">刷新暂时失败，仍显示上次的内容。{error}</p>}
        <p className="node-kicker">{node.status&&<span className={`status-chip status-${node.status}`} title={statusTitle[node.status]}>{statusLabel[node.status]}</span>}{node.domain&&<span>{node.domain}</span>}{node.from&&<a className="node-from" href={node.from.unit?`/c/${encodeURIComponent(node.from.course)}/#/lesson/${encodeURIComponent(node.from.unit)}`:`/c/${encodeURIComponent(node.from.course)}/`}>来自 {[node.from.course_title??node.from.course,node.from.title].filter(Boolean).join(' · ')}</a>}</p>
        <h1>{node.title}</h1>
        <div className="node-layout">
          <div className="node-body lesson">{node.fragment?<FragmentBody node={node}/>:<Markdown text={node.md}/>}</div>
          <aside className="node-links" aria-label="连线">
            {node.fragment&&<Branches node={node}/>}
            {!!node.lessons?.length&&<section><h2>相关讲义</h2><ul>{node.lessons.map(l=><li key={`${l.course}/${l.unit}`}><a href={`/c/${encodeURIComponent(l.course)}/#/lesson/${encodeURIComponent(l.unit)}`}>{l.title}</a></li>)}</ul></section>}
            <LinkList title="连到" links={node.links_out}/>
            <LinkList title="被谁连到" links={node.links_in}/>
          </aside>
        </div>
      </article>}</main></>;
}
