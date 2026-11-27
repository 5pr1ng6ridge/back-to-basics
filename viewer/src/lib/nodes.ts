import { useEffect, useRef } from 'react';
import type { NodeStatus } from './types';
export const statusLabel:Record<NodeStatus,string>={seed:'待归位',placed:'已归位',sprout:'发芽'};
const kinds:Record<string,string>={fragment:'碎片',concept:'概念',theorem:'定理',definition:'定义',method:'方法',exercise:'习题',connection:'联系',extension:'拓展',application:'应用'};
export function kindName(kind?:string):string {return kind?kinds[kind]??kind:'';}
export function nodeFromHash(hash:string):string|null {
  const match=/^#\/node\/([^/]+)$/.exec(hash);
  if(!match)return null;
  try {return decodeURIComponent(match[1]);} catch {return null;}
}
// Obsidian edits happen outside the desk: reload when the learner comes back to this tab or window.
export function useFocusRefresh(load:()=>void) {
  const latest=useRef(load);latest.current=load;
  useEffect(()=>{
    const focus=()=>latest.current();
    const visible=()=>{if(document.visibilityState==='visible')latest.current();};
    // The sidebar's Claude session writes the vault too: it announces finished steps with this event.
    window.addEventListener('focus',focus);window.addEventListener('study:changed',focus);document.addEventListener('visibilitychange',visible);
    return ()=>{window.removeEventListener('focus',focus);window.removeEventListener('study:changed',focus);document.removeEventListener('visibilitychange',visible);};
  },[]);
}
