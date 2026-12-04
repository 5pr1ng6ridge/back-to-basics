// Answers typed into a lesson but not handed in yet;「继续」submits them first so Claude sees them.
import { useEffect, useRef } from 'react';
const waiting=new Set<()=>Promise<boolean>>();
// submit resolves to false when the answer could not be handed in (the question itself shows why).
export function useUnsent(active:boolean,submit:()=>Promise<boolean>) {
  const latest=useRef(submit);latest.current=submit;
  useEffect(()=>{
    if(!active)return;
    const run=()=>latest.current();
    waiting.add(run);return ()=>{waiting.delete(run);};
  },[active]);
}
export async function submitUnsent():Promise<boolean> {
  return (await Promise.all([...waiting].map(run=>run()))).every(Boolean);
}
