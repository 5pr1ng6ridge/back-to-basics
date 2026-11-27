// What the learner is looking at right now, so a sidebar message can say "this page" without copy-paste.
// Routes are read from the URL at send time; the source pane and the course page register what only they know.
import { nodeFromHash } from './nodes';

export interface SourcePage {sid:string;pdf:number;label:string}
export interface DeskContext {
  page:'home'|'graph'|'node'|'lesson'|'outline';
  course?:string;unit?:string;heading?:string;node?:string;at?:string;
  source?:{sid:string;pdf:number};selection?:string;
}

let source:SourcePage|null=null;
let cite:((sid:string,printed:string)=>void)|null=null;
export function setSourcePage(value:SourcePage|null) {source=value;}
export function sourcePage():SourcePage|null {return source;}
// The course page opens citations in its own source pane; elsewhere the chat falls back to the page image.
export function setCiteHandler(handler:((sid:string,printed:string)=>void)|null) {cite=handler;}
export function citeHandler() {return cite;}

function decode(value:string):string|undefined {try {return decodeURIComponent(value);} catch {return undefined;}}

// The lesson heading the reader has scrolled to: the last one above the top edge of the reading area.
export function currentHeading(root:ParentNode=document):string|undefined {
  const top=(root.querySelector('.app-header')?.getBoundingClientRect().bottom??0)+80;
  let found:string|undefined;
  for(const element of root.querySelectorAll<HTMLElement>('main .lesson [data-heading]')) {
    if(element.getBoundingClientRect().top>top)break;
    found=element.dataset.heading;
  }
  return found;
}

export function locate(location:Pick<Location,'pathname'|'hash'>=window.location):DeskContext {
  const course=/^\/c\/([^/]+)\/$/.exec(location.pathname),hash=location.hash;
  if(course) {
    const id=decode(course[1]),lesson=/^#\/lesson\/([^/]+)$/.exec(hash),unit=lesson?decode(lesson[1]):undefined;
    return unit?{page:'lesson',course:id,unit}:{page:'outline',course:id};
  }
  const node=nodeFromHash(hash);
  if(node!==null)return {page:'node',node};
  if(hash==='#/graph'||hash.startsWith('#/graph?')) {
    const at=new URLSearchParams(hash.split('?')[1]).get('at');
    return at?{page:'graph',at}:{page:'graph'};
  }
  return {page:'home'};
}

export function deskContext(selection?:string):DeskContext {
  const context=locate();
  if(context.page==='lesson') {const heading=currentHeading();if(heading)context.heading=heading;}
  if(source&&(context.page==='lesson'||context.page==='outline'))context.source={sid:source.sid,pdf:source.pdf};
  if(selection?.trim())context.selection=selection.trim();
  return context;
}

function heading(selector:string):string {return document.querySelector(selector)?.textContent?.trim()??'';}
// A short human label for the context chip; the server writes the authoritative one into the transcript.
export function contextLabel(context:DeskContext):string {
  const parts:string[]=[];
  if(context.page==='lesson')parts.push(heading('main .lesson h1')||context.unit||'讲义');
  else if(context.page==='outline')parts.push('课程目录');
  else if(context.page==='node')parts.push(heading('.node-page h1')||'节点');
  else if(context.page==='graph')parts.push('知识图谱');
  else parts.push('书桌首页');
  if(context.source&&source)parts.push(`原书 ${source.label}`);
  return parts.join(' · ');
}
