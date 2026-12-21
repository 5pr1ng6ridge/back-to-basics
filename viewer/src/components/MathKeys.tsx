import { useCallback, useEffect, useLayoutEffect, useRef, useState, type RefObject } from 'react';
import { createPortal } from 'react-dom';
import { applySnippet } from '../lib/mathinput';
import { DISPLAY, INLINE, keyDisplay, keyInsert, keyTitle, type MathKey } from '../lib/mathkeys';
import { MathText } from '../widgets/Shared';

// Buttons cancel pointer and mouse presses so the text box keeps focus (and, on a tablet or phone, the keyboard stays up).
function hold(event:React.SyntheticEvent) {event.preventDefault();}
export function MathBar({keys,onInsert,disabled,className=''}:{keys:MathKey[];onInsert:(insert:string)=>void;disabled?:boolean;className?:string}) {
  const button=(id:string,title:string,insert:string,content:React.ReactNode)=><button key={id} type="button" aria-label={title} title={title} disabled={disabled}
    onPointerDown={hold} onMouseDown={hold} onClick={()=>onInsert(insert)}>{content}</button>;
  return <div className={`math-toolbar ${className}`.trim()} role="toolbar" aria-label="公式快捷栏">
    {button('inline','行内公式 $…$（Ctrl+M）',INLINE,<span className="math-delim">$…$</span>)}
    {button('display','独立成行的公式 $$…$$',DISPLAY,<span className="math-delim">$$</span>)}
    <span className="toolbar-gap" aria-hidden="true"/>
    {keys.map((key,i)=>button(`k${i}`,keyTitle(key),keyInsert(key),<MathText tex={keyDisplay(key)}/>))}
  </div>;
}

// Typing a key into a box: the selection fills the first slot, the caret lands in the next one.
export function useSnippetInsert(text:string,setText:(value:string)=>void,field:RefObject<HTMLTextAreaElement|null>) {
  const caret=useRef<number|null>(null);
  useLayoutEffect(()=>{
    const element=field.current;
    if(caret.current===null||!element)return;
    element.focus();element.setSelectionRange(caret.current,caret.current);caret.current=null;
  },[text,field]);
  return (snippet:string)=>{
    const element=field.current;if(!element)return;
    const result=applySnippet(text,element.selectionStart,element.selectionEnd,snippet);
    caret.current=result.caret;setText(result.text);
  };
}

export function useCoarsePointer() {
  const query='(pointer: coarse)';
  const [coarse,setCoarse]=useState(()=>window.matchMedia?.(query).matches??false);
  useEffect(()=>{
    const media=window.matchMedia?.(query);if(!media)return;
    const change=()=>setCoarse(media.matches);media.addEventListener?.('change',change);
    return ()=>media.removeEventListener?.('change',change);
  },[]);
  return coarse;
}

// The bottom edge of what is visible: just above the on-screen keyboard when it is up.
function useVisibleBottom() {
  const [bottom,setBottom]=useState<number|null>(null);
  useEffect(()=>{
    const view=window.visualViewport;
    const update=()=>setBottom(view?view.offsetTop+view.height:window.innerHeight);
    update();view?.addEventListener('resize',update);view?.addEventListener('scroll',update);window.addEventListener('resize',update);
    return ()=>{view?.removeEventListener('resize',update);view?.removeEventListener('scroll',update);window.removeEventListener('resize',update);};
  },[]);
  return bottom;
}

// On touch screens the bar rides on top of the keyboard while an answer box is being typed in.
export function DockedMathBar(props:{keys:MathKey[];onInsert:(insert:string)=>void;disabled?:boolean}) {
  const bottom=useVisibleBottom();
  if(bottom===null)return null;
  return createPortal(<div className="math-dock" style={{transform:`translateY(${bottom}px) translateY(-100%)`}}><MathBar {...props} className="docked"/></div>,document.body);
}

// Focus, with a short grace period on blur so a tap on the bar that briefly blurs the box doesn't pull the bar away mid-tap.
export function useFocused() {
  const [focused,setFocused]=useState(false),timer=useRef<ReturnType<typeof setTimeout>|null>(null);
  useEffect(()=>()=>{if(timer.current)clearTimeout(timer.current);},[]);
  const onFocus=useCallback(()=>{if(timer.current)clearTimeout(timer.current);timer.current=null;setFocused(true);},[]);
  const onBlur=useCallback(()=>{timer.current=setTimeout(()=>setFocused(false),180);},[]);
  return {focused,onFocus,onBlur};
}
