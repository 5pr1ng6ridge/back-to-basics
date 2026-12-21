// Formula shortcut keys: the open course's own set (course.yaml `math_keys`, chosen by Claude for the course or edited
// on the settings page), else a general built-in set. The course page publishes its keys here so the sidebar,
// which lives outside the course page, offers the same ones.
import { useSyncExternalStore } from 'react';

export interface MathKey {tex:string;insert?:string;label?:string}
export const DEFAULT_KEYS:MathKey[]=[
  {label:'分式',tex:'\\frac{a}{b}',insert:'\\frac{#}{#}'},
  {label:'上标',tex:'x^{n}',insert:'^{#}'},
  {label:'下标',tex:'x_{i}',insert:'_{#}'},
  {label:'根号',tex:'\\sqrt{x}',insert:'\\sqrt{#}'},
  {label:'向量（粗体）',tex:'\\boldsymbol{v}',insert:'\\boldsymbol{#}'},
  {label:'长度（范数）',tex:'\\|\\boldsymbol{v}\\|',insert:'\\|#\\|'},
  {label:'2×2 矩阵',tex:'\\left[\\begin{smallmatrix}a&b\\\\c&d\\end{smallmatrix}\\right]',insert:'\\begin{bmatrix} # & # \\\\ # & # \\end{bmatrix}'},
  {label:'乘号',tex:'\\cdot'},
  {label:'θ',tex:'\\theta'},
  {label:'小于等于',tex:'\\le'},
  {label:'不等于',tex:'\\ne'},
  {label:'无穷',tex:'\\infty'},
  {label:'推出',tex:'\\Rightarrow'},
];
export const INLINE='$#$',DISPLAY='\n$$\n#\n$$\n';

// What a key types: its insert, else its TeX; a bare command gets a space so the next letter doesn't run into it.
export function keyInsert(key:MathKey):string {
  if(key.insert)return key.insert;
  return /\\[A-Za-z]+$/.test(key.tex)?key.tex+' ':key.tex;
}
// What the button shows: "#" slots (only meaningful in insert) are drawn as empty boxes.
export function keyDisplay(key:MathKey):string {return key.tex.replace(/#/g,'\\square');}
export const keyTitle=(key:MathKey)=>key.label||key.tex;
// A key typed on the settings page: "#" marks the slots, the button shows boxes in their place.
export function keyFromTyped(text:string):MathKey|null {
  const value=text.trim().replace(/^\$+|\$+$/g,'').trim();
  if(!value)return null;
  return value.includes('#')?{tex:value.replace(/#/g,'\\square'),insert:value}:{tex:value};
}

let current:MathKey[]|null=null;
const listeners=new Set<()=>void>();
export function setCourseKeys(keys:MathKey[]|null|undefined) {
  const next=keys?.length?keys:null;
  if(next===current)return;
  current=next;listeners.forEach(listener=>listener());
}
const subscribe=(listener:()=>void)=>{listeners.add(listener);return ()=>{listeners.delete(listener);};};
const snapshot=()=>current;
export function useMathKeys():MathKey[] {return useSyncExternalStore(subscribe,snapshot,snapshot)??DEFAULT_KEYS;}
