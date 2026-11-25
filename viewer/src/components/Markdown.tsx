import { createContext, useContext, type ComponentProps } from 'react';
import ReactMarkdown, { type Components } from 'react-markdown';
import remarkGfm from 'remark-gfm';
import remarkMath from 'remark-math';
import rehypeKatex from 'rehype-katex';
import { headingId, nodeHref, parseCite, parseNodeLink, urlTransform } from '../lib/markdown';
import { Widget } from '../widgets/Widget';
interface MdNode { type?:string; value?:string; children?:MdNode[]; data?:{hProperties?:Record<string,string>} }
function plain(node:MdNode):string {return node.value??node.children?.map(plain).join('')??'';}
function headingIds() {return (tree:MdNode) => {
  const visit=(node:MdNode) => {
    if(node.type==='heading') {const text=plain(node);node.data={...node.data,hProperties:{id:headingId(text),'data-heading':text}};}
    node.children?.forEach(visit);
  };visit(tree);
};}
export const LessonContext=createContext<{unit:string; openCite:(sid:string,printed:string)=>void}>({unit:'',openCite:()=>{}});
function CiteLink({href,children}:ComponentProps<'a'>) {
  const {openCite}=useContext(LessonContext);const cite=parseCite(href??''),node=parseNodeLink(href??'');
  if(node!==null)return <a className="node-link" href={nodeHref(node)}>{children}</a>;
  return cite?<button type="button" className="page-chip" onClick={()=>openCite(cite.sid,cite.printed)} title="打开教材页">{children}</button>:<a href={href}>{children}</a>;
}
const components:Components={
  a:CiteLink,
  pre:({node,children})=>{
    const code=node?.children[0];
    if(code?.type==='element'&&code.tagName==='code') {
      const classes=code.properties.className;
      const lang=Array.isArray(classes)?classes.map(String).find(c=>c.startsWith('language-widget:')):undefined;
      if(lang) return <Widget type={lang.slice('language-widget:'.length)} source={code.children.map(child=>child.type==='text'?child.value:'').join('')}/>;
    }
    return <pre>{children}</pre>;
  },
};
export function Markdown({text}:{text:string}) {
  return <ReactMarkdown remarkPlugins={[remarkGfm,remarkMath,headingIds]} rehypePlugins={[[rehypeKatex,{strict:'ignore'}]]} urlTransform={urlTransform} components={components}>{text}</ReactMarkdown>;
}
// One line of Markdown + math without a wrapping paragraph (widget titles).
export function InlineMarkdown({text}:{text:string}) {
  return <ReactMarkdown remarkPlugins={[remarkMath]} rehypePlugins={[[rehypeKatex,{strict:'ignore'}]]} urlTransform={urlTransform} disallowedElements={['p']} unwrapDisallowed>{text}</ReactMarkdown>;
}
