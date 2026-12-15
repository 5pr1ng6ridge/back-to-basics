import { useEffect, useRef, useState } from 'react';
import { LASSO_TARGETS, addSnip, captureRegion, lassoState, openSidebar, startLasso, stopLasso, thin, useLasso, type Point } from '../lib/lasso';

// A dashed loop, the drawing tool's mark on the buttons that start it.
export function LassoGlyph() {
  return <svg className="lasso-glyph" viewBox="0 0 16 16" aria-hidden="true"><ellipse cx="8" cy="6.5" rx="6" ry="4.3" fill="none" stroke="currentColor" strokeWidth="1.4" strokeDasharray="2.2 1.6"/><path d="M6.2 10.6c-.6 1.4.2 2.6 1.6 3.4" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round"/></svg>;
}

// onStart runs only when drawing really begins (not when the box already holds the most pictures it can send).
export function LassoButton({className='icon-button',label='圈一块发给 Claude',disabled=false,onStart}:{className?:string;label?:string;disabled?:boolean;onStart?:()=>void}) {
  return <button type="button" className={`${className} lasso-button`} aria-label={label} title={label} disabled={disabled}
    onClick={()=>{startLasso();if(lassoState().active)onStart?.();}}><LassoGlyph/></button>;
}

function path(points:Point[]):string {return points.map((p,i)=>`${i?'L':'M'}${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join('');}

// While the lasso is on, a press on a page image or a figure draws a loop instead of scrolling, dragging or clicking;
// letting go crops what the loop holds and puts it into the sidebar's message box.
export function LassoLayer() {
  const {active}=useLasso();
  const [points,setPoints]=useState<Point[]>([]),[working,setWorking]=useState(false),[error,setError]=useState('');
  const drawing=useRef<{target:Element;points:Point[];pointer:number}|null>(null);
  useEffect(()=>{
    if(!active)return;
    if(!document.querySelector(LASSO_TARGETS)){stopLasso('这一页没有能圈的原书页或图。先打开原书，或者翻到有图的讲义。');openSidebar();return;}
    setError('');
    document.body.classList.add('lassoing');
    const targetOf=(event:Event)=>{
      const element=event.target instanceof Element?event.target:null;
      return element&&!element.closest('.lasso-hint')?element.closest(LASSO_TARGETS):null;
    };
    const swallow=(event:Event)=>{event.preventDefault();event.stopPropagation();};
    const down=(event:PointerEvent)=>{
      if(event.pointerType==='mouse'&&event.button!==0)return;
      const target=targetOf(event);
      if(!target||drawing.current)return;
      swallow(event);
      drawing.current={target,points:[{x:event.clientX,y:event.clientY}],pointer:event.pointerId};
      setPoints(drawing.current.points);setError('');
    };
    const move=(event:PointerEvent)=>{
      const d=drawing.current;if(!d||event.pointerId!==d.pointer)return;
      swallow(event);
      d.points=[...d.points,{x:event.clientX,y:event.clientY}];setPoints(d.points);
    };
    const up=(event:PointerEvent)=>{
      const d=drawing.current;if(!d||event.pointerId!==d.pointer)return;
      swallow(event);drawing.current=null;
      const loop=thin(d.points);
      if(event.type==='pointercancel'||loop.length<4){setPoints([]);if(event.type!=='pointercancel')setError('按住不放，绕着要问的部分画一圈。');return;}
      setWorking(true);
      void captureRegion(d.target,loop).then(snip=>{addSnip(snip);openSidebar();})
        .catch((e:unknown)=>setError(e instanceof Error?e.message:'没能截下这一块，再试一次。'))
        .finally(()=>{setWorking(false);setPoints([]);});
    };
    // A loop drawn on a linked image or a figure's handle must not also follow the link or move the handle.
    const click=(event:MouseEvent)=>{if(targetOf(event))swallow(event);};
    const drag=(event:DragEvent)=>{if(targetOf(event))event.preventDefault();};
    const key=(event:KeyboardEvent)=>{if(event.key==='Escape'){swallow(event);drawing.current=null;stopLasso();}};
    const options={capture:true,passive:false};
    window.addEventListener('pointerdown',down,options);window.addEventListener('pointermove',move,options);
    window.addEventListener('pointerup',up,options);window.addEventListener('pointercancel',up,options);
    window.addEventListener('click',click,true);window.addEventListener('dragstart',drag,true);window.addEventListener('keydown',key,true);
    return ()=>{
      window.removeEventListener('pointerdown',down,options);window.removeEventListener('pointermove',move,options);
      window.removeEventListener('pointerup',up,options);window.removeEventListener('pointercancel',up,options);
      window.removeEventListener('click',click,true);window.removeEventListener('dragstart',drag,true);window.removeEventListener('keydown',key,true);
      document.body.classList.remove('lassoing');drawing.current=null;setPoints([]);
    };
  },[active]);
  if(!active&&!working)return null;
  return <>
    <div className="lasso-hint" role="status">
      <span className={error?'error':undefined}>{working?'正在截下这一块…':error||'在原书页或图上按住拖动，圈出要问的部分'}</span>
      <button type="button" className="quiet" onClick={()=>stopLasso()} disabled={working}>取消</button>
    </div>
    {points.length>1&&<svg className="lasso-draw" aria-hidden="true"><path d={path(points)+(working?'Z':'')}/></svg>}
  </>;
}
