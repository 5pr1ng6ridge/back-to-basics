// Circle part of a page image or a figure and hand that crop to the Claude sidebar.
// The store outlives the sidebar: on narrow screens the panel closes while the learner draws.
import { useSyncExternalStore } from 'react';
import { ASK_EVENT } from './ask';

export interface Point {x:number;y:number}
export interface Box {left:number;top:number;width:number;height:number}
export interface Snip {id:string;dataUrl:string;mediaType:'image/png'|'image/jpeg';label:string;width:number;height:number}
export const MAX_SNIPS=4;
// Long side of the picture sent to Claude; larger crops are scaled down to this.
export const MAX_SIDE=1600;
// What can be circled: original pages, lesson figures and diagrams, images in lessons and notes.
export const LASSO_TARGETS='.source-page img, .vector-figure, .mermaid-figure, main img';

interface State {active:boolean;snips:Snip[];note:string}
let state:State={active:false,snips:[],note:''};
const listeners=new Set<()=>void>();
function set(change:Partial<State>) {state={...state,...change};listeners.forEach(fn=>fn());}
const subscribe=(fn:()=>void)=>{listeners.add(fn);return ()=>{listeners.delete(fn);};};
export function useLasso():State {return useSyncExternalStore(subscribe,()=>state,()=>state);}
export function lassoState():State {return state;}

export function startLasso() {
  if(state.snips.length>=MAX_SNIPS){set({note:`最多附 ${MAX_SNIPS} 张图，先删掉一张。`});openSidebar();return;}
  set({active:true,note:''});
}
export function stopLasso(note='') {set({active:false,note});}
export function addSnip(snip:Snip) {set({snips:[...state.snips,snip].slice(0,MAX_SNIPS),active:false,note:''});}
export function removeSnip(id:string) {set({snips:state.snips.filter(snip=>snip.id!==id)});}
export function clearSnips() {set({snips:[],note:''});}
export function clearNote() {if(state.note)set({note:''});}
// Opens the sidebar without touching the draft (the panel only takes text from a string detail).
export function openSidebar() {window.dispatchEvent(new CustomEvent(ASK_EVENT));}
export function resetLassoForTests() {state={active:false,snips:[],note:''};listeners.forEach(fn=>fn());}

export function bounds(points:Point[]):Box {
  const xs=points.map(p=>p.x),ys=points.map(p=>p.y);
  const left=Math.min(...xs),top=Math.min(...ys);
  return {left,top,width:Math.max(...xs)-left,height:Math.max(...ys)-top};
}
// The part of the circled box that lies on the target, with a little margin so the stroke isn't cut.
export function cropBox(points:Point[],target:Box,pad=10):Box|null {
  const b=bounds(points);
  const left=Math.max(target.left,b.left-pad),top=Math.max(target.top,b.top-pad);
  const right=Math.min(target.left+target.width,b.left+b.width+pad),bottom=Math.min(target.top+target.height,b.top+b.height+pad);
  return right-left<12||bottom-top<12?null:{left,top,width:right-left,height:bottom-top};
}
// Pixels of output per CSS pixel: the source's own resolution, but never more than MAX_SIDE on the long side.
export function outputScale(box:Box,sourceScale:number,max=MAX_SIDE):number {
  return Math.min(sourceScale,max/Math.max(box.width,box.height));
}
// Drop points closer than `min` pixels to the previous one; a pointer reports far more than a lasso needs.
export function thin(points:Point[],min=2):Point[] {
  const kept:Point[]=[];
  for(const p of points){const last=kept.at(-1);if(!last||Math.hypot(p.x-last.x,p.y-last.y)>=min)kept.push(p);}
  return kept;
}

function text(element:Element|null|undefined):string {return element?.textContent?.replace(/\s+/g,' ').trim()??'';}
function clip(value:string,limit=60) {return value.length>limit?value.slice(0,limit)+'…':value;}
// Tells Claude where the crop came from; the server puts it into the message's desk context.
export function describeTarget(target:Element):string {
  if(target.closest('.source-page')) {
    const page=text(target.closest('.source-page')?.querySelector('figcaption'));
    const book=text(document.querySelector('.material-select option:checked'));
    return `原书${book?`《${clip(book,30)}》`:''} ${page}`.trim();
  }
  if(target.matches('.vector-figure')) {
    const title=target.querySelector('[role="img"]')?.getAttribute('aria-label')?.split('，')[0]??'';
    const caption=text(target.querySelector('.figure-caption'));
    return `讲义里的图${title||caption?`「${clip(title||caption)}」`:''}`;
  }
  if(target.matches('.mermaid-figure'))return '讲义里的流程图';
  const alt=(target as HTMLImageElement).alt?.trim();
  return `${document.querySelector('.node-page')?'笔记':'讲义'}里的图片${alt?`「${clip(alt)}」`:''}`;
}

function themeBackground():string {
  for(const element of [document.querySelector('main'),document.body]) {
    const color=element?getComputedStyle(element).backgroundColor:'';
    if(color&&color!=='transparent'&&!/rgba\(.*,\s*0\)$/.test(color))return color;
  }
  return '#fbf8f0';
}

async function sourceOf(target:Element):Promise<{image:CanvasImageSource;scale:number}> {
  const rect=target.getBoundingClientRect();
  if(target instanceof HTMLImageElement) {
    if(!target.complete||!target.naturalWidth)await target.decode();
    return {image:target,scale:target.naturalWidth/rect.width};
  }
  // Figures and diagrams are SVG plus HTML labels; draw them the way the page shows them, fonts included.
  const scale=Math.min(3,Math.max(2,window.devicePixelRatio||1));
  const {domToCanvas}=await import('modern-screenshot');
  const canvas=await domToCanvas(target,{scale,backgroundColor:themeBackground(),
    filter:node=>!(node instanceof Element&&node.matches('button, input, .figure-tools'))});
  return {image:canvas,scale};
}

// Crop the circled box, wash out what lies outside the loop and draw the loop, so Claude sees exactly what was meant.
export async function captureRegion(target:Element,points:Point[]):Promise<Snip> {
  const rect=target.getBoundingClientRect();
  const box=cropBox(points,{left:rect.left,top:rect.top,width:rect.width,height:rect.height});
  if(!box)throw new Error('圈得太小了，再圈大一点。');
  const {image,scale}=await sourceOf(target);
  const k=outputScale(box,scale),width=Math.max(1,Math.round(box.width*k)),height=Math.max(1,Math.round(box.height*k));
  const canvas=document.createElement('canvas');canvas.width=width;canvas.height=height;
  const g=canvas.getContext('2d');
  if(!g)throw new Error('这个浏览器画不了图。');
  g.fillStyle=themeBackground();g.fillRect(0,0,width,height);
  g.drawImage(image,(box.left-rect.left)*scale,(box.top-rect.top)*scale,box.width*scale,box.height*scale,0,0,width,height);
  const loop=new Path2D();
  points.forEach((p,i)=>{const x=(p.x-box.left)*k,y=(p.y-box.top)*k;if(i)loop.lineTo(x,y);else loop.moveTo(x,y);});
  loop.closePath();
  const outside=new Path2D();outside.rect(0,0,width,height);outside.addPath(loop);
  g.fillStyle='rgba(255,255,255,.55)';g.fill(outside,'evenodd');
  g.lineWidth=Math.max(2,3*k);g.lineJoin='round';g.strokeStyle='#d9480f';g.stroke(loop);
  let dataUrl=canvas.toDataURL('image/png'),mediaType:Snip['mediaType']='image/png';
  // Photos of pages compress badly as PNG; keep each picture well under the server's 3.7 MB.
  if(dataUrl.length>2_400_000){dataUrl=canvas.toDataURL('image/jpeg',.9);mediaType='image/jpeg';}
  return {id:Math.random().toString(36).slice(2,10),dataUrl,mediaType,label:describeTarget(target),width,height};
}
