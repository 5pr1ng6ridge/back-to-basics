// Sidebar conversation with the Claude Code session the desk server hosts (server: desk_chat.py).
import { useCallback, useEffect, useRef, useState } from 'react';
import type { DeskContext } from './deskContext';

interface Base {id:string;v:number}
// Pictures the learner circled on the desk travel with the message; the server keeps them and serves them back by id.
export interface ChatImage {id:string;label?:string}
export interface UserItem extends Base {kind:'user';text:string;context?:string;images?:ChatImage[]}
export interface AssistantItem extends Base {kind:'assistant';text:string;streaming?:boolean}
export interface ToolItem extends Base {kind:'tool';name:string;label:string;input:string;status:'running'|'done'|'error'|'stopped';result?:string}
export type PermissionStatus='pending'|'allowed'|'denied'|'expired';
export interface PermissionItem extends Base {kind:'permission';tool:string;label:string;description:string;input:string;status:PermissionStatus}
export interface NoticeItem extends Base {kind:'notice';text:string;tone:'info'|'error'}
export type ChatItem=UserItem|AssistantItem|ToolItem|PermissionItem|NoticeItem;
export type Phase='idle'|'starting'|'thinking'|'writing'|'tool'|'permission';
// auto: Claude runs tools without asking (Claude Code bypassPermissions); ask: permission cards in the sidebar.
export type Mode='auto'|'ask';
export interface ChatSnapshot {epoch:string;version:number;full:boolean;busy:boolean;phase:Phase;session_id:string|null;model:string|null;turns:number;mode:Mode;items:ChatItem[]}
// local: the computer running the desk; lan: a paired device on the same network (an iPad).
export type Access='local'|'lan';
export interface Device {id:string;name:string;paired?:string;last_seen?:string;last_ip?:string|null}
export interface ChatInfo extends ChatSnapshot {ready:boolean;root:string;access:Access;device:Device|null}
export interface DeviceList {devices:Device[];code_expires_in:number|null;urls:string[];listening:string}
export type Decision='allow'|'deny';
export interface OutgoingImage {data:string;media_type:string;label:string}
// A conversation Claude Code kept for this vault, from the sidebar or a terminal; the sidebar can pick it up again.
export interface SessionSummary {id:string;title:string;updated:string;started:string|null;prompts:number;entrypoint:string|null;desk:boolean;current:boolean}
export const chatImageHref=(id:string)=>`/api/chat/image/${encodeURIComponent(id)}`;

// Snapshots are either complete or carry only items changed since the client's version; merge keeps order.
export function mergeItems(items:ChatItem[],snapshot:ChatSnapshot):ChatItem[] {
  if(snapshot.full)return snapshot.items;
  if(!snapshot.items.length)return items;
  const index=new Map(items.map((item,i)=>[item.id,i])),next=[...items];
  for(const item of snapshot.items) {
    const at=index.get(item.id);
    if(at===undefined){index.set(item.id,next.length);next.push(item);} else next[at]=item;
  }
  return next;
}

// Desk pages listen for this to reload fragments, nodes and the map after Claude changed the vault.
export const CHANGED_EVENT='study:changed';
function changedTools(before:ChatItem[],after:ChatItem[]):boolean {
  const old=new Map(before.map(item=>[item.id,item]));
  return after.some(item=>item.kind==='tool'&&item.status==='done'&&(old.get(item.id) as ToolItem|undefined)?.status!=='done');
}

// pair: this device was never paired, or the computer removed it.
export class ApiError extends Error {pair:boolean;constructor(message:string,pair=false){super(message);this.pair=pair;}}
export async function read<T>(response:Response):Promise<T> {
  const data=await response.json().catch(()=>null) as (T&{error?:string;pair?:boolean})|null;
  if(!response.ok||!data)throw new ApiError(data?.error??`请求失败 (${response.status})`,response.status===401&&!!data?.pair);
  return data;
}
export async function post<T>(path:string,body:unknown):Promise<T> {
  return read<T>(await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}));
}
export const chatApi={
  send:(text:string,context:Partial<DeskContext>|null,images:OutgoingImage[]=[])=>post<{ok:boolean;context:string}>('/api/chat/send',images.length?{text,context,images}:{text,context}),
  sessions:async()=>read<{sessions:SessionSummary[];current:string|null}>(await fetch('/api/chat/sessions')),
  switchTo:(id:string)=>post<{ok:boolean}>('/api/chat/switch',{id}),
  decide:(id:string,decision:Decision)=>post<{ok:boolean}>('/api/chat/decide',{id,decision}),
  stop:()=>post<{ok:boolean}>('/api/chat/stop',{}),
  reset:()=>post<{ok:boolean}>('/api/chat/new',{}),
  release:()=>post<{ok:boolean}>('/api/chat/release',{}),
  setMode:(mode:Mode)=>post<{ok:boolean;mode:Mode}>('/api/chat/mode',{mode}),
  pair:(code:string,name:string)=>post<{ok:boolean;device:Device}>('/api/pair',{code,name}),
};
export const deviceApi={
  list:async()=>read<DeviceList>(await fetch('/api/devices')),
  code:()=>post<{code:string;expires_in:number}>('/api/devices/code',{}),
  cancel:()=>post<{ok:boolean}>('/api/devices/cancel',{}),
  remove:(id:string)=>post<{ok:boolean}>('/api/devices/remove',{id}),
};

export type ChatStatus='loading'|'ready'|'pair'|'local-only'|'error';
export interface ChatState {status:ChatStatus;error:string;connected:boolean;items:ChatItem[];busy:boolean;phase:Phase;sessionId:string|null;model:string|null;mode:Mode;ready:boolean;root:string;access:Access;device:Device|null}
const initial:ChatState={status:'loading',error:'',connected:false,items:[],busy:false,phase:'idle',sessionId:null,model:null,mode:'auto',ready:true,root:'',access:'local',device:null};

// Loads the transcript, then follows the server's event stream while the sidebar (or a button on the page) needs it.
export function useChat(enabled:boolean):ChatState&{retry:()=>void} {
  const [state,setState]=useState<ChatState>(initial),[attempt,setAttempt]=useState(0);
  const current=useRef(initial);
  const update=useCallback((change:Partial<ChatState>)=>{current.current={...current.current,...change};setState(current.current);},[]);
  const apply=useCallback((snapshot:ChatSnapshot)=>{
    const before=current.current,items=mergeItems(before.items,snapshot);
    update({items,busy:snapshot.busy,phase:snapshot.phase,sessionId:snapshot.session_id,model:snapshot.model,mode:snapshot.mode??'auto'});
    if(before.status==='ready'&&((before.busy&&!snapshot.busy)||changedTools(before.items,items)))window.dispatchEvent(new Event(CHANGED_EVENT));
  },[update]);
  useEffect(()=>{
    // Forget the old snapshot while nobody follows the conversation: a stale "idle" would look like a finished turn.
    if(!enabled){update({status:'loading',connected:false,busy:false,phase:'idle'});return;}
    let closed=false,source:EventSource|null=null;
    update({status:'loading',error:''});
    void fetch('/api/chat').then(async response=>{
      const data=await response.json().catch(()=>null) as (ChatInfo&{error?:string;local_only?:boolean;pair?:boolean})|null;
      if(closed)return;
      if(response.status===403&&data?.local_only){update({status:'local-only',error:data.error??''});return;}
      if(response.status===401&&data?.pair){update({status:'pair',error:''});return;}
      if(!response.ok||!data||!Array.isArray(data.items))throw new Error(data?.error??'书桌服务还不支持侧边栏，请重启书桌');
      apply({...data,full:true});update({status:'ready',ready:data.ready,root:data.root,access:data.access??'local',device:data.device??null});
      source=new EventSource('/api/chat/events');
      source.onopen=()=>update({connected:true});
      source.onerror=()=>update({connected:false});
      source.addEventListener('chat',(event:MessageEvent<string>)=>{
        try {apply(JSON.parse(event.data) as ChatSnapshot);update({connected:true});} catch {/* A malformed event is skipped; the next one is complete enough. */}
      });
    }).catch(e=>{if(!closed)update({status:'error',error:(e as Error).message});});
    return ()=>{closed=true;source?.close();};
  },[enabled,attempt,apply,update]);
  const retry=useCallback(()=>setAttempt(n=>n+1),[]);
  return {...state,retry};
}
