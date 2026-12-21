import type { MathKey } from './mathkeys';
// How Claude teaches: one main prompt plus named modes, editable on the settings page (server: teaching.py).
import { post, read } from './chat';

export interface ModeName {id:string;name:string;hint:string}
export interface TeachingMode extends ModeName {prompt:string;builtin:boolean;edited:boolean}
export interface CourseTeaching {mode:string;modes:ModeName[]}
export interface TeachingSettings {main:{text:string;edited:boolean};default:string;modes:TeachingMode[];limits:{main:number;prompt:number;name:number;hint:number}}
type Saved=TeachingSettings&{saved?:string};
export const teachingApi={
  get:async()=>read<TeachingSettings>(await fetch('/api/teaching')),
  main:(text:string|null)=>post<Saved>('/api/teaching/main',{text}),
  mode:(mode:{id?:string;name:string;hint:string;prompt:string})=>post<Saved>('/api/teaching/mode',mode),
  remove:(id:string)=>post<Saved>('/api/teaching/remove',{id}),
  setDefault:(id:string)=>post<Saved>('/api/teaching/default',{id}),
  course:(course:string,mode:string)=>post<Saved>('/api/teaching/course',{course,mode}),
  keys:(course:string,keys:MathKey[]|null)=>post<{course:string;math_keys:MathKey[]|null}>('/api/teaching/keys',{course,keys}),
};
