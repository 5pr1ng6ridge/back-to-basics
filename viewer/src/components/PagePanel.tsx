import { Icon } from './Icon';
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { getJson } from '../lib/api';
import { setSourcePage } from '../lib/deskContext';
import { LassoButton } from './Lasso';
import type { Material, MaterialPages } from '../lib/types';
export interface Citation {sid:string;printed:string}
const WIDTH_KEY='study-source-width';
export function readPaneWidth():number {try {const n=Number(localStorage.getItem(WIDTH_KEY));return n>=300&&n<=1200?n:480;}catch{return 480;}}
export function clampPaneWidth(width:number,viewport=window.innerWidth) {return Math.max(300,Math.min(width,Math.max(300,viewport-380)));}
const TOOLS_KEY='study-source-tools';
function readCollapsed() {try{return localStorage.getItem(TOOLS_KEY)==='collapsed';}catch{return false;}}
function readPage(sid:string) {try{return Number(localStorage.getItem(`study-source-page:${sid}`))||1;}catch{return 1;}}
function pageLabel(data:MaterialPages,index:number) {const printed=data.printed[index];return printed==null?`PDF ${index+1}`:`p.${printed} · PDF ${index+1}`;}
export function pageAt(offsets:number[],top:number) {
  let low=0,high=offsets.length-2;
  while(low<high){const mid=Math.ceil((low+high)/2);if(offsets[mid]<=top)low=mid;else high=mid-1;}
  return low;
}
function PageImage({sid,pdf,label,width,height,root,onMeasure}:{sid:string;pdf:number;label:string;width:number;height:number;root:HTMLDivElement|null;onMeasure:(pdf:number,height:number)=>void}) {
  const ref=useRef<HTMLElement>(null);
  const [near,setNear]=useState(false),[error,setError]=useState(false);
  useEffect(()=>{
    if(!root||!ref.current)return;
    if(typeof IntersectionObserver==='undefined'){setNear(true);return;}
    const observer=new IntersectionObserver(entries=>{if(entries.some(e=>e.isIntersecting)){setNear(true);observer.disconnect();}},{root,rootMargin:'800px 0px'});
    observer.observe(ref.current);return ()=>observer.disconnect();
  },[root]);
  return <figure ref={ref} className="source-page" data-pdf={pdf} style={{width}}><figcaption>{label}</figcaption><div className="source-image" style={{minHeight:height}}>{near&&(error?<p role="alert">图片加载失败。<button onClick={()=>{setError(false);setNear(false);requestAnimationFrame(()=>setNear(true));}}>重试</button></p>:<img src={`api/page/${encodeURIComponent(sid)}/${pdf}.png`} alt={label} style={{width}} onError={()=>setError(true)} onLoad={event=>{const image=event.currentTarget;if(image.naturalWidth)onMeasure(pdf,width*image.naturalHeight/image.naturalWidth);}}/>)}</div></figure>;
}
export function PagePanel({citation,materials,width,onWidth,onClose,headerHeight=72}:{citation:Citation|null;materials:Material[];width:number;onWidth:(width:number)=>void;onClose:()=>void;headerHeight?:number}) {
  const [sid,setSid]=useState(()=>citation?.sid??materials[0]?.id??''),[data,setData]=useState<MaterialPages|null>(null),[zoom,setZoom]=useState(1),[error,setError]=useState(''),[jump,setJump]=useState(''),[current,setCurrent]=useState(1),[highlight,setHighlight]=useState(0);
  const [wide,setWide]=useState(()=>window.matchMedia('(min-width: 1000px)').matches),[viewport,setViewport]=useState({width:Math.min(width,window.innerWidth)-32,height:700,top:0});
  const [root,setRoot]=useState<HTMLDivElement|null>(null),[measured,setMeasured]=useState<Record<number,number>>({}),[collapsed,setCollapsed]=useState(readCollapsed);
  const panel=useRef<HTMLDivElement>(null),drag=useRef<{x:number;width:number}|null>(null),highlightTimer=useRef<ReturnType<typeof setTimeout>|undefined>(undefined);
  // Keep a page-relative anchor while image sizes and zoom change the offsets.
  const anchor=useRef({pdf:1,fraction:0});
  const imageWidth=Math.max(200,viewport.width-32)*zoom;
  const offsets=useMemo(()=>{
    const result=[0];
    data?.sizes.forEach(([w,h],index)=>result.push(result.at(-1)!+(measured[index+1]??imageWidth*h/w)+52));
    return result;
  },[data,imageWidth,measured]);
  useEffect(()=>{setMeasured({});},[sid,imageWidth]);
  useEffect(()=>{
    const media=window.matchMedia('(min-width: 1000px)');const change=()=>setWide(media.matches);
    media.addEventListener?.('change',change);return ()=>media.removeEventListener?.('change',change);
  },[]);
  useEffect(()=>{
    if(!root)return;
    const update=()=>setViewport(old=>({...old,width:root.clientWidth||Math.min(width,window.innerWidth),height:root.clientHeight||700}));update();
    if(typeof ResizeObserver==='undefined')return;
    const observer=new ResizeObserver(update);observer.observe(root);return ()=>observer.disconnect();
  },[root,width]);
  useEffect(()=>{
    const previous=document.activeElement as HTMLElement|null;
    const overflow=document.body.style.overflow;if(!wide){document.body.style.overflow='hidden';panel.current?.focus();}
    function key(event:KeyboardEvent){
      if(event.key==='Escape'&&(!wide||panel.current?.contains(document.activeElement))){event.preventDefault();onClose();}
      if(event.key==='Tab'&&!wide){const list=panel.current?.querySelectorAll<HTMLElement>('button:not(:disabled), input, select, [tabindex="0"]');if(!list?.length)return;const first=list[0],last=list[list.length-1];if(event.shiftKey&&(document.activeElement===first||document.activeElement===panel.current)){event.preventDefault();last.focus();}else if(!event.shiftKey&&(document.activeElement===last||document.activeElement===panel.current)){event.preventDefault();first.focus();}}
    }
    document.addEventListener('keydown',key);return ()=>{if(!wide)document.body.style.overflow=overflow;document.removeEventListener('keydown',key);if(!wide)previous?.focus();};
  },[onClose,wide]);
  useEffect(()=>{
    if(citation)setSid(citation.sid);
  },[citation]);
  useEffect(()=>{
    if(!sid)return;
    const controller=new AbortController();setData(null);setMeasured({});setError('');
    void getJson<MaterialPages>(`api/materials/${encodeURIComponent(sid)}`,controller.signal).then(value=>{if(!controller.signal.aborted)setData(value);}).catch(e=>{if(!controller.signal.aborted)setError((e as Error).message);});
    return ()=>controller.abort();
  },[sid]);
  const go=useCallback((pdf:number,flash=false)=>{
    if(!data||!root)return;
    const page=Math.max(1,Math.min(data.page_count,pdf));const top=offsets[page-1]??0;
    anchor.current={pdf:page,fraction:0};
    root.scrollTop=top;setViewport(old=>({...old,top}));setCurrent(page);
    try{localStorage.setItem(`study-source-page:${sid}`,String(page));}catch{/* Private browsing may disallow storage. */}
    if(flash){setHighlight(page);clearTimeout(highlightTimer.current);highlightTimer.current=setTimeout(()=>setHighlight(0),1600);}
  },[data,root,offsets,sid]);
  useLayoutEffect(()=>{
    if(!data||!root)return;
    const index=Math.min(data.page_count,anchor.current.pdf)-1;
    const top=offsets[index]+anchor.current.fraction*(offsets[index+1]-offsets[index]);
    root.scrollTop=top;setViewport(old=>({...old,top:root.scrollTop}));
  },[offsets,root]);
  const goRef=useRef(go);goRef.current=go;
  useEffect(()=>()=>clearTimeout(highlightTimer.current),[]);
  useLayoutEffect(()=>{
    if(!data||!root)return;
    if(citation?.sid===data.sid){
      const index=data.printed.findIndex(p=>p!=null&&String(p)===citation.printed);
      if(index>=0){goRef.current(index+1,true);return;}
      const controller=new AbortController();
      void getJson<{pdf:number}>(`api/resolve/${encodeURIComponent(data.sid)}/${encodeURIComponent(citation.printed)}`,controller.signal).then(value=>{if(!controller.signal.aborted)goRef.current(value.pdf,true);}).catch(e=>{if(!controller.signal.aborted)setError((e as Error).message);});
      return ()=>controller.abort();
    }
    goRef.current(readPage(data.sid));
  },[data,root,citation]);
  // The sidebar tells Claude which source page is open.
  useEffect(()=>{if(data&&data.sid===sid)setSourcePage({sid,pdf:current,label:pageLabel(data,current-1)});},[data,sid,current]);
  useEffect(()=>()=>setSourcePage(null),[]);
  const measure=useCallback((pdf:number,height:number)=>setMeasured(old=>Math.abs((old[pdf]??0)-height)<1?old:{...old,[pdf]:height}),[]);
  function submitJump(){
    if(!data)return;
    const value=jump.trim();const index=data.printed.findIndex(p=>p!=null&&String(p)===value);
    const pdf=/^#\d+$/.test(value)?Number(value.slice(1)):index+1;
    if(pdf<1||pdf>data.page_count){setError('找不到这个页码。输入印刷页码，或用 # 加 PDF 页码。');return;}
    setError('');go(pdf,true);
  }
  function toggleTools(){const next=!collapsed;setCollapsed(next);try{localStorage.setItem(TOOLS_KEY,next?'collapsed':'open');}catch{/* Storage is optional. */}}
  function resize(next:number){const value=clampPaneWidth(next);onWidth(value);try{localStorage.setItem(WIDTH_KEY,String(value));}catch{/* Storage is optional. */}}
  const start=data?pageAt(offsets,Math.max(0,viewport.top-900)):0,end=data?Math.min(data.page_count,pageAt(offsets,viewport.top+viewport.height+900)+1):0;
  const choices=materials.some(m=>m.id===sid)?materials:[...materials,{id:sid,title:data?.title??sid}];
  return <div className={`source-shell ${wide?'docked':'overlay'}`} style={{'--pane-width':`${width}px`,'--header-height':`${headerHeight}px`} as React.CSSProperties} onClick={event=>{if(!wide&&event.target===event.currentTarget)onClose();}}>
    <div className="page-panel" role={wide?'complementary':'dialog'} aria-modal={wide?undefined:true} aria-labelledby="page-title" ref={panel} tabIndex={-1}>
      {wide&&<div className="pane-divider" role="separator" aria-label="调整原书栏宽度" aria-orientation="vertical" aria-valuemin={300} aria-valuemax={Math.max(300,window.innerWidth-380)} aria-valuenow={width} tabIndex={0} onKeyDown={e=>{if(['ArrowLeft','ArrowRight','Home','End'].includes(e.key)){e.preventDefault();resize(e.key==='Home'?300:e.key==='End'?window.innerWidth-380:width+(e.key==='ArrowLeft'?24:-24));}}} onPointerDown={e=>{drag.current={x:e.clientX,width};e.currentTarget.setPointerCapture?.(e.pointerId);}} onPointerMove={e=>{if(drag.current)resize(drag.current.width+drag.current.x-e.clientX);}} onPointerUp={()=>{drag.current=null;}} onPointerCancel={()=>{drag.current=null;}}/>}
      <header className="page-bar"><h2 id="page-title" className="sr-only">教材原书</h2><select className="material-select" aria-label="教材" title={data?.title} value={sid} onChange={e=>{setSid(e.target.value);setJump('');}}>{choices.map(m=><option value={m.id} key={m.id}>{m.short??m.title}</option>)}</select><p className="page-position" aria-live="polite">{data?pageLabel(data,current-1):'正在打开…'}{data&&` / ${data.page_count}`}</p><LassoButton label="在这页上圈一块发给 Claude"/><button className="icon-button" aria-expanded={!collapsed} aria-controls="page-tools" aria-label={collapsed?'展开工具栏':'收起工具栏'} title={collapsed?'展开缩放与跳页':'收起缩放与跳页'} onClick={toggleTools}><span aria-hidden="true" className={collapsed?'chevron down':'chevron'}/></button><button className="icon-button" onClick={onClose} aria-label="关闭教材原页" title="关闭（Esc）"><Icon name="close" size={17}/></button></header>
      {!collapsed&&<div className="page-toolbar" id="page-tools"><select aria-label="缩放" value={zoom} onChange={e=>setZoom(+e.target.value)}><option value={1}>适应宽度</option><option value={1.25}>125%</option><option value={1.5}>150%</option><option value={2}>200%</option></select><form onSubmit={e=>{e.preventDefault();submitJump();}}><input aria-label="跳转页码" value={jump} onChange={e=>setJump(e.target.value)} placeholder="页码或 #PDF"/><button aria-label="前往" title="前往" disabled={!data}><Icon name="next" size={17}/></button></form></div>}
      {error&&<p className="load-warning" role="alert">{error}</p>}
      <div className="page-image-scroll" ref={setRoot} onScroll={e=>{const element=e.currentTarget;const top=element.scrollTop;setViewport(old=>({...old,top}));if(data){const index=pageAt(offsets,top);const page=index+1;anchor.current={pdf:page,fraction:(top-offsets[index])/(offsets[index+1]-offsets[index])};setCurrent(page);try{localStorage.setItem(`study-source-page:${sid}`,String(page));}catch{/* Storage is optional. */}}}}>
        {data?<div className="page-list" style={{width:Math.max(imageWidth,viewport.width-32)}} data-total-pages={data.page_count}><div aria-hidden="true" style={{height:offsets[start]??0}}/>{Array.from({length:end-start},(_,i)=>{const index=start+i;return <div key={`${sid}/${index}`} className={highlight===index+1?'cite-highlight':''}><PageImage sid={sid} pdf={index+1} label={pageLabel(data,index)} width={imageWidth} height={measured[index+1]??imageWidth*data.sizes[index][1]/data.sizes[index][0]} root={root} onMeasure={measure}/></div>;} )}<div aria-hidden="true" style={{height:(offsets[data.page_count]??0)-(offsets[end]??0)}}/></div>:<p>{error?'教材暂时无法加载。':'正在加载连续页面…'}</p>}
      </div>
    </div>
  </div>;
}
