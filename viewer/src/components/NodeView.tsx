import { Fragment, useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { nodeHref } from '../lib/markdown';
import { kindName, statusLabel, useFocusRefresh } from '../lib/nodes';
import type { NodeDetail, NodeLink, NodeStatus } from '../lib/types';
import { InlineMarkdown, Markdown } from './Markdown';

const URL_PATTERN=/(https?:\/\/[^\s<>"'，。；、）]+)/g;
// The original text is shown exactly as saved; only bare web addresses become links.
function RawText({text}:{text:string}) {
  return <>{text.split(URL_PATTERN).map((part,i)=>i%2?<a key={i} href={part} target="_blank" rel="noreferrer noopener">{part}</a>:<Fragment key={i}>{part}</Fragment>)}</>;
}
const notes:Record<NodeStatus,(path:string)=>ReactNode>={
  seed:()=>'还没归位。下次和 AI 对话时，它会帮这条找到领域和相关节点，并写一份理解草稿。',
  placed:path=><>这是 AI 写的草稿。在 Obsidian 里打开 <code>{path}</code>，把这一段改成你自己的话，就算发芽。</>,
  sprout:()=>'这是你改过的版本，AI 不会再覆盖它。',
};
function FragmentBody({node}:{node:NodeDetail}) {
  const fragment=node.fragment!,status=node.status??'seed';
  return <>
    <section><h2>原文</h2><blockquote className="fragment-raw"><RawText text={fragment.raw}/></blockquote></section>
    <section><h2>理解（草稿）</h2>{fragment.draft?<Markdown text={fragment.draft}/>:null}<p className="node-note">{notes[status](node.path)}</p></section>
    {fragment.question&&<section><h2>想一想</h2><Markdown text={fragment.question}/></section>}
  </>;
}
function LinkList({title,links,empty}:{title:string;links:NodeLink[];empty:string}) {
  return <section><h2>{title}<span>{links.filter(link=>link.id).length}</span></h2>{links.length?<ul>{links.map((link,i)=><li key={link.id??`missing-${i}`}>
    {link.id?<a href={nodeHref(link.id)}>{link.title}</a>:<span className="missing-link" title="库里还没有这篇笔记">{link.title}（未建）</span>}
    {link.kind&&<span className="kind-tag">{kindName(link.kind)}</span>}
    {link.why&&<p><InlineMarkdown text={link.why}/></p>}
  </li>)}</ul>:<p className="muted">{empty}</p>}</section>;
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
  const connected=node?new Set([...node.links_out,...node.links_in].map(link=>link.id).filter(Boolean)).size:0;
  return <><header className="app-header"><div className="header-title"><strong>学习书桌</strong>{node&&<span className="muted">{kindName(node.kind)}</span>}</div><nav aria-label="书桌导航"><a href="/">书桌首页</a><a href={`/#/graph?at=${encodeURIComponent(id)}`}>在图谱中定位</a></nav></header>
    <main className="node-main">{missing?<div className="empty-state" role="alert">找不到这个节点，可能已经改名或删除。<p><a href="/">回到书桌首页</a></p></div>
      :!node?(error?<p role="alert" className="load-warning">节点加载失败：{error} <button onClick={load}>重新加载</button></p>:<p className="empty-state">正在打开…</p>)
      :<article className="node-page">
        {error&&<p className="load-warning" role="status">刷新暂时失败，仍显示上次的内容。{error}</p>}
        <p className="node-kicker"><span className="kind-tag">{kindName(node.kind)}</span>{node.status&&<span className={`status-chip status-${node.status}`}>{statusLabel[node.status]}</span>}{node.domain&&<span>{node.domain}</span>}<span className="muted">连着 {connected} 个节点</span></p>
        <h1>{node.title}</h1>{node.vault&&<p className="obsidian-link"><a href={`obsidian://open?${new URLSearchParams({vault:node.vault,file:node.path}).toString().replaceAll('+','%20')}`}>在 Obsidian 打开 ↗</a></p>}
        <div className="node-layout">
          <div className="node-body lesson">{node.fragment?<FragmentBody node={node}/>:<Markdown text={node.md}/>}</div>
          <aside className="node-links" aria-label="连线">
            {!!node.lessons?.length&&<section><h2>相关讲义</h2><ul>{node.lessons.map(l=><li key={`${l.course}/${l.unit}`}><a href={`/c/${encodeURIComponent(l.course)}/#/lesson/${encodeURIComponent(l.unit)}`}>{l.title}</a></li>)}</ul></section>}
            <LinkList title="连到" links={node.links_out} empty={node.status==='seed'?'归位后会连到相关节点。':'还没有连到别的节点。'}/>
            <LinkList title="被谁连到" links={node.links_in} empty="还没有节点连到这里。"/>
          </aside>
        </div>
      </article>}</main></>;
}
