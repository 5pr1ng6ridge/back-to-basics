import { createContext, useContext, type ComponentProps } from 'react';
import ReactMarkdown, { type Components } from 'react-markdown';
import remarkGfm from 'remark-gfm';
import remarkMath from 'remark-math';
import rehypeKatex from 'rehype-katex';
import { headingId, nodeHref, parseCite, parseNodeLink, splitDisplayMath, urlTransform } from '../lib/markdown';
import { Widget } from '../widgets/Widget';
import { Mermaid } from './Mermaid';
import { remarkCallouts } from '../lib/callouts';
interface MdNode { type?:string; value?:string; children?:MdNode[]; data?:{hProperties?:Record<string,string>} }
function plain(node:MdNode):string {return node.value??node.children?.map(plain).join('')??'';}
function headingIds() {return (tree:MdNode) => {
  const visit=(node:MdNode) => {
    if(node.type==='heading') {const text=plain(node);node.data={...node.data,hProperties:{id:headingId(text),'data-heading':text}};}
    node.children?.forEach(visit);
  };visit(tree);
};}
// citeHref: where there is no source pane (sidebar on non-course pages) a citation is a plain link instead of a button.
export const LessonContext=createContext<{unit:string; openCite:(sid:string,printed:string)=>void; citeHref?:(sid:string,printed:string)=>string}>({unit:'',openCite:()=>{}});
function CiteLink({href,children}:ComponentProps<'a'>) {
  const {openCite,citeHref}=useContext(LessonContext);const cite=parseCite(href??''),node=parseNodeLink(href??'');
  if(node!==null)return <a className="node-link" href={nodeHref(node)}>{children}</a>;
  if(cite&&citeHref)return <a className="page-chip" href={citeHref(cite.sid,cite.printed)} target="_blank" rel="noopener noreferrer" title="打开教材页">{children}</a>;
  return cite?<button type="button" className="page-chip" onClick={()=>openCite(cite.sid,cite.printed)} title="打开教材页">{children}</button>:<a href={href}>{children}</a>;
}
const components:Components={
  a:CiteLink,
  pre:({node,children})=>{
    const code=node?.children[0];
    if(code?.type==='element'&&code.tagName==='code') {
      const classes=code.properties.className;
      const lang=Array.isArray(classes)?classes.map(String).find(c=>c.startsWith('language-widget:')):undefined;
      const source=()=>code.children.map(child=>child.type==='text'?child.value:'').join('');
      if(lang) return <Widget type={lang.slice('language-widget:'.length)} source={source()}/>;
      if(Array.isArray(classes)&&classes.includes('language-mermaid')) return <Mermaid source={source()}/>;
    }
    return <pre>{children}</pre>;
  },
};
// Chat replies: same links and math, but no heading anchors or interactive widgets (those belong to lessons).
const chatComponents:Components={a:CiteLink};
export function Markdown({text,chat=false}:{text:string;chat?:boolean}) {
  return <ReactMarkdown remarkPlugins={chat?[remarkGfm,remarkMath,remarkCallouts]:[remarkGfm,remarkMath,headingIds,remarkCallouts]} rehypePlugins={[[rehypeKatex,{strict:'ignore'}]]} urlTransform={urlTransform} components={chat?chatComponents:components}>{splitDisplayMath(text)}</ReactMarkdown>;
}
// One line of Markdown + math without a wrapping paragraph (widget titles).
export function InlineMarkdown({text}:{text:string}) {
  return <ReactMarkdown remarkPlugins={[remarkMath]} rehypePlugins={[[rehypeKatex,{strict:'ignore'}]]} urlTransform={urlTransform} disallowedElements={['p']} unwrapDisallowed>{text}</ReactMarkdown>;
}
