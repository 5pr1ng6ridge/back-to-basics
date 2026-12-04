// What page buttons need from the sidebar conversation: say something right away, and see whether Claude is busy.
import { createContext } from 'react';
import type { Phase } from './chat';

export interface DeskChat {open:boolean;busy:boolean;phase:Phase;tell:(text:string)=>Promise<void>;show:()=>void}
export const DeskChatContext=createContext<DeskChat>({open:false,busy:false,phase:'idle',tell:async()=>{},show:()=>{}});
export const phaseLabels:Record<Phase,string>={idle:'',starting:'正在接通 Claude',thinking:'正在思考',writing:'正在回答',tool:'正在动手',permission:'等你决定是否允许'};
