import { Icon } from './Icon';
import { createContext, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { ASK_EVENT, CHAT_DRAFT_KEY } from '../lib/ask';
import { ApiError, chatApi, chatImageHref, deviceApi, useChat, type ChatItem, type Decision, type Device, type DeviceList, type Mode, type PermissionItem, type SessionSummary, type ToolItem } from '../lib/chat';
import { DeskChatContext, phaseLabels, type DeskChat } from '../lib/deskChat';
import { citeHandler, contextLabel, deskContext, locate, type DeskContext } from '../lib/deskContext';
import { clearNote, lassoState, removeSnip, useLasso } from '../lib/lasso';
import { LassoButton, LassoLayer } from './Lasso';
import { MathBar, useSnippetInsert } from './MathKeys';
import { INLINE, useMathKeys } from '../lib/mathkeys';
import { LessonContext, Markdown } from './Markdown';

const MATH_KEY='study-chat-math',OPEN_KEY='study-chat-open',DRAFT_KEY=CHAT_DRAFT_KEY,WIDTH_KEY='study-chat-width',SIDE_KEY='study-chat-side';
// Which edge of the window the sidebar sits on; the source pane always stays on the right.
export type Side='left'|'right';
function stored(key:string):string {try {return localStorage.getItem(key)??'';} catch {return '';}}
function store(key:string,value:string) {try {if(value)localStorage.setItem(key,value);else localStorage.removeItem(key);} catch {/* Storage is optional. */}}

function useWide(query='(min-width: 1100px)') {
  const [wide,setWide]=useState(()=>window.matchMedia?.(query).matches??false);
  useEffect(()=>{
    const media=window.matchMedia?.(query);if(!media)return;
    const change=()=>setWide(media.matches);media.addEventListener?.('change',change);
    return ()=>media.removeEventListener?.('change',change);
  },[query]);
  return wide;
}

// The docked sidebar keeps the page at least this wide; dragging its edge stays between the two limits.
export function clampChatWidth(width:number,viewport=window.innerWidth):number {
  return Math.round(Math.max(320,Math.min(width,760,viewport-560)));
}
const defaultChatWidth=()=>clampChatWidth(Math.min(460,Math.max(340,window.innerWidth*.28)));
function readChatWidth():number|null {const n=Number(stored(WIDTH_KEY));return n>=320&&n<=760?n:null;}
// Width the docked sidebar takes from the page (0 when it is closed or slides over), so the source pane can make room.
export const ChatWidth=createContext(0);

// Every desk page sits in this shell: the Claude sidebar docks on the right on wide screens, slides over on narrow ones.
// Other devices on the network (an iPad) get the same sidebar once paired; the server decides who may use it.
export function DeskShell({children}:{children:ReactNode}) {
  const [open,setOpen]=useState(()=>stored(OPEN_KEY)==='1'),wide=useWide();
  const [saved,setSaved]=useState(readChatWidth),[viewport,setViewport]=useState(()=>window.innerWidth);
  const [side,setSide]=useState<Side>(()=>stored(SIDE_KEY)==='left'?'left':'right');
  const changeSide=useCallback((next:Side)=>{setSide(next);store(SIDE_KEY,next==='left'?'left':'');},[]);
  const toggle=useCallback((next:boolean)=>{setOpen(next);store(OPEN_KEY,next?'1':'');},[]);
  useEffect(()=>{const change=()=>setViewport(window.innerWidth);window.addEventListener('resize',change);return ()=>window.removeEventListener('resize',change);},[]);
  // A button elsewhere on the desk asked Claude something: open the sidebar; the panel picks the text up.
  useEffect(()=>{const ask=()=>toggle(true);window.addEventListener(ASK_EVENT,ask);return ()=>window.removeEventListener(ASK_EVENT,ask);},[toggle]);
  // After a page button spoke while the sidebar is closed, stay connected until that turn ends.
  const [waiting,setWaiting]=useState(false),chat=useChat(open||waiting);
  useEffect(()=>{if(waiting&&chat.status!=='loading'&&!chat.busy)setWaiting(false);},[waiting,chat.status,chat.busy]);
  const tell=useCallback(async(text:string)=>{
    try {await chatApi.send(text,deskContext());}
    catch(e) {if(e instanceof ApiError&&e.pair){toggle(true);return;}throw e;}
    // On narrow screens the sidebar would cover the lesson Claude is about to extend.
    if(wide)toggle(true);else setWaiting(true);
  },[toggle,wide]);
  const desk=useMemo<DeskChat>(()=>({open,busy:chat.busy||waiting,phase:chat.phase,tell,show:()=>toggle(true)}),[open,waiting,chat.busy,chat.phase,tell,toggle]);
  const width=clampChatWidth(saved??defaultChatWidth(),viewport),docked=open&&wide;
  const resize=useCallback((next:number|null)=>{
    const value=next===null?null:clampChatWidth(next);
    setSaved(value);store(WIDTH_KEY,value===null?'':String(value));
  },[]);
  return <DeskChatContext value={desk}><ChatWidth value={docked?width:0}><div className={`desk-shell${docked?' chat-docked':''}${side==='left'?' chat-left':''}`} style={{'--chat-width':`${width}px`} as React.CSSProperties}>{children}
    <LassoLayer/>
    {open?<ChatPanel chat={chat} docked={wide} side={side} onSide={changeSide} width={width} onWidth={resize} onClose={()=>toggle(false)}/>
      :<button type="button" className="chat-launcher" onClick={()=>toggle(true)} aria-label="打开 Claude 侧边栏" title="问 Claude"><Icon name="chat" size={20}/><span className="launcher-label">问 Claude</span></button>}
  </div></ChatWidth></DeskChatContext>;
}

// Drag the sidebar's inner edge to resize it; arrow keys work too, double-click goes back to the default width.
function ChatDivider({width,onWidth,side}:{width:number;onWidth:(width:number|null)=>void;side:Side}) {
  // Moving the edge towards the page widens the sidebar: leftwards when it sits on the right, rightwards when on the left.
  const toward=side==='left'?1:-1;
  const drag=useRef<{x:number;width:number}|null>(null),lastClick=useRef(0);
  const end=()=>{drag.current=null;document.body.classList.remove('resizing');};
  // Firefox reports neither dblclick nor a click count once the pointer was captured, so two quick clicks are counted here.
  const click=()=>{const now=Date.now();if(now-lastClick.current<400){lastClick.current=0;onWidth(null);}else lastClick.current=now;};
  return <div className="chat-divider" role="separator" aria-label="调整侧边栏宽度" aria-orientation="vertical" aria-valuemin={320} aria-valuemax={clampChatWidth(760)} aria-valuenow={width} tabIndex={0}
    onKeyDown={event=>{if(['ArrowLeft','ArrowRight','Home','End'].includes(event.key)){event.preventDefault();onWidth(event.key==='Home'?320:event.key==='End'?760:width+toward*(event.key==='ArrowRight'?24:-24));}}}
    onClick={click}
    onPointerDown={event=>{drag.current={x:event.clientX,width};event.currentTarget.setPointerCapture?.(event.pointerId);document.body.classList.add('resizing');}}
    onPointerMove={event=>{if(drag.current)onWidth(drag.current.width+toward*(event.clientX-drag.current.x));}}
    onPointerUp={end} onPointerCancel={end}/>;
}

const permissionDone:Record<string,string>={allowed:'已允许这一次',denied:'已拒绝',expired:'这次请求已结束'};
const toolMarks:Record<ToolItem['status'],string>={running:'…',done:'✓',error:'✕',stopped:'–'};

function suggestions(context:DeskContext):string[] {
  if(context.page==='lesson')return ['这一节在讲什么？用一句话说。','这页的定理为什么成立？','给我出一道检验理解的小题。'];
  if(context.page==='node')return ['这条和哪些笔记有关？','帮我把这条说得更准确一点。'];
  return ['记一下：','我接下来学点什么好？'];
}

// Citations open the course page's source pane when there is one; elsewhere they link to the original page image.
function openCite(sid:string,printed:string) {citeHandler()?.(sid,printed);}
export function citePageHref(sid:string,printed:string):string {return `/api/cite/${encodeURIComponent(sid)}/${encodeURIComponent(printed)}`;}

function ToolList({items}:{items:ToolItem[]}) {
  return <ul className="chat-tools">{items.map(item=><li key={item.id} className={`tool-${item.status}`}><details>
    <summary><span className="tool-mark" aria-label={{running:'进行中',done:'完成',error:'出错',stopped:'已中止'}[item.status]}>{toolMarks[item.status]}</span><span className="tool-label">{item.label||item.name}</span></summary>
    <pre>{item.input}</pre>{item.result&&<pre className="tool-result">{item.result}</pre>}
  </details></li>)}</ul>;
}

function PermissionCard({item,onDecide}:{item:PermissionItem;onDecide:(id:string,decision:Decision)=>void}) {
  const pending=item.status==='pending';
  return <div className={`chat-permission${pending?' pending':''}`} role="group" aria-label="授权请求">
    <p><strong>Claude 想要</strong> {item.label||item.tool}</p>
    {item.description&&item.description!==item.label&&!item.label.endsWith(item.description)&&<p className="muted">{item.description}</p>}
    <details><summary>具体内容</summary><pre>{item.input}</pre></details>
    {pending?<div className="permission-actions">
      <button type="button" className="primary" onClick={()=>onDecide(item.id,'allow')}>允许</button>
      <button type="button" onClick={()=>onDecide(item.id,'deny')}>拒绝</button>
    </div>:<p className="permission-status">{permissionDone[item.status]??item.status}</p>}
  </div>;
}

type Row=Exclude<ChatItem,ToolItem>|{kind:'tools';id:string;items:ToolItem[]};
function rows(items:ChatItem[]):Row[] {
  const result:Row[]=[];
  for(const item of items) {
    if(item.kind==='assistant'&&!item.text.trim())continue;
    const last=result.at(-1);
    if(item.kind==='tool'&&last?.kind==='tools')last.items.push(item);
    else if(item.kind==='tool')result.push({kind:'tools',id:item.id,items:[item]});
    else result.push(item);
  }
  return result;
}

// iPad Safari keeps fixed elements under the on-screen keyboard; size the panel to the visible part of the page instead.
function useVisibleViewport(ref:React.RefObject<HTMLElement|null>) {
  useEffect(()=>{
    const viewport=window.visualViewport,element=ref.current;
    if(!viewport||!element)return;
    const update=()=>{element.style.setProperty('--vv-top',`${Math.max(0,viewport.offsetTop)}px`);element.style.setProperty('--vv-height',`${viewport.height}px`);};
    update();viewport.addEventListener('resize',update);viewport.addEventListener('scroll',update);
    return ()=>{viewport.removeEventListener('resize',update);viewport.removeEventListener('scroll',update);};
  },[ref]);
}

function guessName():string {
  const agent=navigator.userAgent;
  // iPadOS Safari reports itself as a Mac; touch support gives it away.
  if(/iPad/.test(agent)||(/Macintosh/.test(agent)&&navigator.maxTouchPoints>1))return 'iPad';
  if(/iPhone/.test(agent))return 'iPhone';
  if(/Android/.test(agent))return 'Android 设备';
  return '';
}

function PairForm({onPaired}:{onPaired:()=>void}) {
  const [code,setCode]=useState(''),[name,setName]=useState(guessName),[busy,setBusy]=useState(false),[error,setError]=useState('');
  async function pair() {
    const digits=code.replace(/\D/g,'');
    if(digits.length!==6||busy)return;
    setBusy(true);setError('');
    try {await chatApi.pair(digits,name.trim());onPaired();}
    catch(e) {setError((e as Error).message);}
    finally {setBusy(false);}
  }
  return <form className="chat-pair" onSubmit={event=>{event.preventDefault();void pair();}}>
    <p><strong>这台设备还没配对。</strong></p>
    <ol><li>在运行书桌的电脑上打开侧边栏，点「⋯」→「设备」→「配对新设备」。</li><li>把电脑上显示的 6 位数字填在下面。</li></ol>
    <label>配对码<input value={code} onChange={event=>setCode(event.target.value.replace(/[^\d ]/g,'').slice(0,7))} inputMode="numeric" autoComplete="one-time-code" placeholder="000000" aria-label="配对码" autoFocus/></label>
    <label>这台设备叫<input value={name} onChange={event=>setName(event.target.value.slice(0,40))} placeholder="例如：我的 iPad" aria-label="设备名称"/></label>
    {error&&<p className="error" role="alert">{error}</p>}
    <button type="submit" className="primary" disabled={busy||code.replace(/\D/g,'').length!==6}>{busy?'正在配对…':'配对'}</button>
  </form>;
}

function when(value?:string):string {
  if(!value)return '';
  const date=new Date(value);
  return Number.isNaN(date.getTime())?value:date.toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'});
}

// Only the computer running the desk sees this: show a pairing code, list paired devices, remove one.
function DevicesPanel() {
  const [data,setData]=useState<DeviceList|null>(null),[code,setCode]=useState(''),[left,setLeft]=useState(0),[error,setError]=useState(''),[confirm,setConfirm]=useState('');
  const load=useCallback(()=>{void deviceApi.list().then(value=>{setData(value);setError('');if(value.code_expires_in===null)setCode('');}).catch(e=>setError((e as Error).message));},[]);
  useEffect(()=>{load();const timer=setInterval(load,2000);return ()=>clearInterval(timer);},[load]);
  useEffect(()=>{if(!code)return;const timer=setInterval(()=>setLeft(old=>{if(old<=1){setCode('');return 0;}return old-1;}),1000);return ()=>clearInterval(timer);},[code]);
  async function newCode() {
    try {const value=await deviceApi.code();setCode(value.code);setLeft(value.expires_in);setError('');} catch(e) {setError((e as Error).message);}
  }
  async function remove(device:Device) {
    if(confirm!==device.id){setConfirm(device.id);return;}
    setConfirm('');
    try {await deviceApi.remove(device.id);load();} catch(e) {setError((e as Error).message);}
  }
  const lan=data&&data.urls.length>0;
  return <section className="chat-devices" aria-label="设备">
    {data&&!lan&&<p className="chat-banner">书桌现在只在这台电脑上监听，iPad 连不上。用 <code>打开学习书桌.sh --lan</code> 启动，或在 <code>.study/vault.yaml</code> 里设 <code>viewer.host: 0.0.0.0</code> 后重启书桌。</p>}
    {lan&&<p>在 iPad 的 Safari 里打开（和电脑连同一个 Wi‑Fi）：{data.urls.map(url=><code key={url} className="device-url">{url}</code>)}</p>}
    {code?<div className="pair-code" role="status"><span>配对码</span><strong aria-label={`配对码 ${code.split('').join(' ')}`}>{code.slice(0,3)} {code.slice(3)}</strong><small>{Math.floor(left/60)}:{String(left%60).padStart(2,'0')} 内有效 · 在 iPad 的侧边栏里输入</small><button type="button" onClick={()=>{setCode('');void deviceApi.cancel().catch(()=>{});}}>取消</button></div>
      :<button type="button" className="primary" onClick={()=>void newCode()}>配对新设备</button>}
    {error&&<p className="error" role="alert">{error}</p>}
    <h3>已配对的设备</h3>
    {data?.devices.length?<ul>{data.devices.map(device=><li key={device.id}><div><strong>{device.name}</strong><small>{device.last_seen?`最近使用 ${when(device.last_seen)}`:''}{device.last_ip?` · ${device.last_ip}`:''}</small></div>
      <button type="button" onClick={()=>void remove(device)}>{confirm===device.id?'确认移除':'移除'}</button></li>)}</ul>
      :<p className="muted">还没有配对的设备。</p>}
  </section>;
}

// In the ⋯ menu: on = Claude reads, writes and runs commands without asking each time. The menu stays open so the change shows.
function ModeItem({mode,disabled,onChange}:{mode:Mode;disabled:boolean;onChange:(mode:Mode)=>void}) {
  const auto=mode==='auto';
  return <button type="button" role="menuitemcheckbox" className="menu-toggle" aria-checked={auto} disabled={disabled} onClick={()=>onChange(auto?'ask':'auto')}
    title={auto?'直接读写和执行命令，不逐次询问':'需要授权时先问你'}>自动执行<span className="toggle" aria-hidden="true"/></button>;
}

// Every conversation Claude Code kept for this vault, newest first; picking one brings back its messages and continues it.
function HistoryPanel({current,busy,onPicked}:{current:string|null;busy:boolean;onPicked:()=>void}) {
  const [list,setList]=useState<SessionSummary[]|null>(null),[error,setError]=useState(''),[switching,setSwitching]=useState('');
  const load=useCallback(()=>{void chatApi.sessions().then(value=>{setList(value.sessions);setError('');}).catch(e=>setError((e as Error).message));},[]);
  useEffect(load,[load,current]);
  async function pick(session:SessionSummary) {
    if(busy||switching||session.current)return;
    setSwitching(session.id);setError('');
    try {await chatApi.switchTo(session.id);onPicked();}
    catch(e) {setError((e as Error).message);load();}
    finally {setSwitching('');}
  }
  return <section className="chat-history" aria-label="历史对话">
    <h3>历史对话</h3>
    {busy&&<p className="muted">这一轮结束后才能换。</p>}
    {error&&<p className="error" role="alert">{error}</p>}
    {list===null?(!error&&<p className="muted">正在读取…</p>)
      :list.length===0?<p className="muted">这个学习库还没有以前的对话。</p>
      :<ul>{list.map(session=><li key={session.id}><button type="button" disabled={busy||!!switching} aria-current={session.current||undefined} onClick={()=>void pick(session)}>
        <strong>{session.title}</strong>
        <small>{when(session.updated)} · {session.prompts} 条{session.current?' · 正在聊':''}{!session.desk?' · 终端':''}{switching===session.id?' · 正在打开…':''}</small>
      </button></li>)}</ul>}
  </section>;
}

function TerminalNote({sessionId,root,busy}:{sessionId:string|null;root:string;busy:boolean}) {
  const [note,setNote]=useState(''),[released,setReleased]=useState(false),command=sessionId?`claude --resume ${sessionId}`:'';
  useEffect(()=>{
    if(!sessionId||busy)return;
    // Two processes writing one conversation would interleave; the desk lets go until the next sidebar message.
    let active=true;setReleased(false);
    void chatApi.release().then(()=>{if(active)setReleased(true);}).catch(()=>{if(active)setNote('交接失败，请收起终端提示后重试。');});
    return ()=>{active=false;};
  },[sessionId,busy]);
  if(!sessionId)return <div className="chat-terminal"><p>还没有对话。在下面说一句话之后，就能在终端里接着聊。</p></div>;
  return <div className="chat-terminal">
    <p>在学习库目录 <code>{root}</code> 里运行：</p>
    <p className="terminal-command"><code>{command}</code><button type="button" onClick={()=>void navigator.clipboard?.writeText(command).then(()=>setNote('已复制'),()=>setNote('没能复制，请手动选中'))}>复制</button></p>
    <p className="muted">{note||(busy?'这一轮结束后可在终端继续。':released?'可以在终端继续。退出终端会话后，再回书桌发消息。':'正在交接会话…')}</p>
  </div>;
}

// Opens upwards from the bottom bar; closes on a pick, a tap elsewhere or Escape.
function useDismiss(open:boolean,ref:React.RefObject<HTMLElement|null>,close:()=>void) {
  useEffect(()=>{
    if(!open)return;
    const away=(event:PointerEvent)=>{if(!ref.current?.contains(event.target as Node))close();};
    // Capture so Escape closes the menu without also closing the slide-over panel.
    const key=(event:KeyboardEvent)=>{if(event.key==='Escape'){event.stopPropagation();close();}};
    document.addEventListener('pointerdown',away);document.addEventListener('keydown',key,true);
    return ()=>{document.removeEventListener('pointerdown',away);document.removeEventListener('keydown',key,true);};
  },[open,ref,close]);
}

type Sheet='history'|'terminal'|'devices';
export function ChatPanel({chat,docked,onClose,width=0,onWidth,side='right',onSide}:{chat:ReturnType<typeof useChat>;docked:boolean;onClose:()=>void;width?:number;onWidth?:(width:number|null)=>void;side?:Side;onSide?:(side:Side)=>void}) {
  const [draft,setDraft]=useState(()=>stored(DRAFT_KEY)),[sending,setSending]=useState(false),[error,setError]=useState('');
  const [attach,setAttach]=useState(true),[selection,setSelection]=useState(''),[label,setLabel]=useState(''),[context,setContext]=useState<DeskContext>(()=>locate());
  const [sheetKind,setSheet]=useState<Sheet|null>(null),[menu,setMenu]=useState(false),lasso=useLasso();
  const panel=useRef<HTMLElement>(null),log=useRef<HTMLDivElement>(null),input=useRef<HTMLTextAreaElement>(null),more=useRef<HTMLDivElement>(null),stick=useRef(true);
  const [math,setMath]=useState(()=>stored(MATH_KEY)==='1'),keys=useMathKeys();
  const closeMenu=useCallback(()=>setMenu(false),[]);
  useDismiss(menu,more,closeMenu);
  // The box grows with the text (up to 40% of the screen) instead of reserving three empty lines.
  useLayoutEffect(()=>{
    const box=input.current;if(!box)return;
    box.style.height='auto';if(box.scrollHeight>0)box.style.height=`${Math.min(box.scrollHeight+2,window.innerHeight*.4)}px`;
  },[draft,chat.status]);
  const changeDraft=(value:string)=>{setDraft(value);store(DRAFT_KEY,value);};
  const insert=useSnippetInsert(draft,changeDraft,input);
  const toggleMath=()=>setMath(old=>{store(MATH_KEY,old?'':'1');return !old;});
  useVisibleViewport(panel);
  // On touch screens focusing the box would pop the keyboard over the page the moment the panel opens.
  useEffect(()=>{if(!window.matchMedia?.('(pointer: coarse)').matches)input.current?.focus();},[]);
  // The overlay owns scrolling while it is open, so the page underneath doesn't drift on iPad.
  useEffect(()=>{
    if(docked)return;
    const previous=document.body.style.overflow;document.body.style.overflow='hidden';
    return ()=>{document.body.style.overflow=previous;};
  },[docked]);
  // Remember the last text the learner selected on the page (focusing the box would otherwise clear it).
  useEffect(()=>{
    const change=()=>{
      const current=document.getSelection(),text=current?.toString().trim()??'';
      if(!text||!current?.anchorNode||panel.current?.contains(current.anchorNode))return;
      setSelection(text.slice(0,1500));
    };
    const moved=()=>setSelection('');
    document.addEventListener('selectionchange',change);window.addEventListener('hashchange',moved);
    return ()=>{document.removeEventListener('selectionchange',change);window.removeEventListener('hashchange',moved);};
  },[]);
  // The chip follows the page as it loads, scrolls and the source pane turns.
  useEffect(()=>{
    const tick=()=>{const current=deskContext();setContext(old=>old.page===current.page&&old.unit===current.unit&&old.node===current.node?old:current);setLabel(contextLabel(current));};
    tick();const timer=setInterval(tick,1000);window.addEventListener('hashchange',tick);
    return ()=>{clearInterval(timer);window.removeEventListener('hashchange',tick);};
  },[]);
  useEffect(()=>{
    if(docked)return;
    const key=(event:KeyboardEvent)=>{if(event.key==='Escape'){event.preventDefault();onClose();}};
    document.addEventListener('keydown',key);return ()=>document.removeEventListener('keydown',key);
  },[docked,onClose]);
  // A prompt handed over from a button on the page lands in the box, ready to send.
  useEffect(()=>{
    const ask=(event:Event)=>{const text=(event as CustomEvent<string>).detail;if(typeof text==='string'){setDraft(text);input.current?.focus();}};
    window.addEventListener(ASK_EVENT,ask);return ()=>window.removeEventListener(ASK_EVENT,ask);
  },[]);
  useLayoutEffect(()=>{if(stick.current&&log.current)log.current.scrollTop=log.current.scrollHeight;},[chat.items,chat.phase,chat.status]);

  async function send(value=draft) {
    const text=value.trim(),snips=lassoState().snips;
    if((!text&&!snips.length)||chat.busy||sending||chat.status!=='ready')return;
    setSending(true);setError('');stick.current=true;
    try {
      await chatApi.send(text,attach?deskContext(selection):selection?{selection:selection.trim()}:null,
        snips.map(snip=>({data:snip.dataUrl,media_type:snip.mediaType,label:snip.label})));
      changeDraft('');setSelection('');setSheet(null);clearNote();snips.forEach(snip=>removeSnip(snip.id));
    } catch(e) {fail(e);}
    finally {setSending(false);}
  }
  // A device removed on the computer finds out on its next request and goes back to the pairing form.
  function fail(e:unknown) {if(e instanceof ApiError&&e.pair)chat.retry();else setError((e as Error).message);}
  async function act(action:()=>Promise<unknown>) {
    setError('');
    try {await action();} catch(e) {fail(e);}
  }
  // The conversation being left stays in 历史对话, so a new one needs no confirmation.
  function startNew() {setSheet(null);void act(chatApi.reset);}

  const busy=chat.busy||sending,usable=chat.status==='ready'&&chat.ready;
  const body=chat.status==='local-only'
    ?<div className="chat-empty" role="alert"><p><strong>这个地址用不了侧边栏。</strong></p><p>侧边栏里的 Claude 能读写学习库、运行命令，只对运行书桌的电脑和同一局域网（或 Tailscale）里配对过的设备开放。请用电脑上的 <code>http://127.0.0.1</code>，或 iPad 上的局域网地址打开书桌。</p></div>
    :chat.status==='pair'?<PairForm onPaired={chat.retry}/>
    :chat.status==='error'?<div className="chat-empty" role="alert"><p>侧边栏没能连上书桌：{chat.error}</p><p><button type="button" onClick={chat.retry}>重试</button></p></div>
    :chat.status==='loading'?<p className="chat-empty muted">正在打开…</p>
    :<>{!chat.ready&&<p className="chat-banner" role="alert">没找到 <code>claude</code> 命令。装好 Claude Code 后重启书桌，或用环境变量 <code>STUDY_CLAUDE</code> 指定它的路径。</p>}
      {chat.items.length===0?<div className="chat-empty">
        <ul className="chat-suggestions">{suggestions(context).map(text=><li key={text}><button type="button" disabled={!usable} onClick={()=>{changeDraft(text);input.current?.focus();}}>{text}</button></li>)}</ul></div>
      :rows(chat.items).map(row=>row.kind==='tools'?<ToolList key={row.id} items={row.items}/>
        :row.kind==='user'?<div key={row.id} className="chat-user" title={row.context?`看着：${row.context}`:undefined}>
          {row.images?.length?<div className="chat-images">{row.images.map(image=><a key={image.id} href={chatImageHref(image.id)} target="_blank" rel="noreferrer" title={image.label}><img src={chatImageHref(image.id)} alt={image.label||'圈出的区域'}/></a>)}</div>:null}
          {row.text&&<p>{row.text}</p>}</div>
        :row.kind==='assistant'?<div key={row.id} className={`chat-assistant lesson${row.streaming?' streaming':''}`}><Markdown chat text={row.text}/></div>
        :row.kind==='permission'?<PermissionCard key={row.id} item={row} onDecide={(id,decision)=>void act(()=>chatApi.decide(id,decision))}/>
        :<p key={row.id} className={`chat-notice${row.tone==='error'?' error':''}`} role={row.tone==='error'?'alert':undefined}>{row.text}</p>)}
      {chat.busy&&<p className="chat-phase" role="status"><span className="dots" aria-hidden="true"/>{phaseLabels[chat.phase]||'正在处理'}</p>}</>;

  const ready=chat.status==='ready',local=chat.access==='local'&&ready;
  const sheet=sheetKind==='terminal'&&local?<TerminalNote sessionId={chat.sessionId} root={chat.root} busy={chat.busy}/>
    :sheetKind==='devices'&&local?<DevicesPanel/>
    :sheetKind==='history'&&ready?<HistoryPanel current={chat.sessionId} busy={chat.busy} onPicked={()=>{stick.current=true;setSheet(null);}}/>:null;
  function pick(next:Sheet) {setSheet(old=>old===next?null:next);setMenu(false);}
  return <>{!docked&&<div className="chat-backdrop" onClick={onClose} aria-hidden="true"/>}
    <aside ref={panel} className={`chat-panel ${docked?'docked':'overlay'} ${side}`} role={docked?'complementary':'dialog'} aria-modal={docked?undefined:true} aria-label="Claude">
      {docked&&onWidth&&<ChatDivider width={width} onWidth={onWidth} side={side}/>}
      <div className="chat-log" ref={log} role="log" aria-busy={chat.busy} onScroll={event=>{const el=event.currentTarget;stick.current=el.scrollHeight-el.scrollTop-el.clientHeight<60;}}>
        <LessonContext value={{unit:'',openCite,citeHref:citeHandler()?undefined:citePageHref}}>{body}</LessonContext>
      </div>
      {sheet&&<div className="chat-sheet">{sheet}<button type="button" className="icon-button sheet-close" onClick={()=>setSheet(null)} aria-label="收起" title="收起"><Icon name="close" size={17}/></button></div>}
      <div className="chat-foot">
        {chat.status!=='local-only'&&chat.status!=='pair'&&<form className="chat-compose" onSubmit={event=>{event.preventDefault();void send();}}>
          {(lasso.snips.length>0||lasso.note)&&<div className="chat-snips">
            {lasso.snips.map(snip=><figure key={snip.id} className="chat-snip"><img src={snip.dataUrl} alt={snip.label}/><figcaption title={snip.label}>{snip.label}</figcaption>
              <button type="button" className="snip-remove" aria-label={`不发送这张图：${snip.label}`} onClick={()=>removeSnip(snip.id)}>×</button></figure>)}
            {lasso.note&&<p className="lasso-note" role="status">{lasso.note}</p>}
          </div>}
          {selection&&<div className="chat-context"><span className="context-chip on selection" title={selection}>引用选中：{selection.length>24?selection.slice(0,24)+'…':selection}<button type="button" aria-label="不引用选中的文字" onClick={()=>setSelection('')}>×</button></span></div>}
          {math&&<MathBar keys={keys} onInsert={insert} disabled={!usable}/>}
          <div className="chat-input">
            <textarea ref={input} aria-label="给 Claude 的消息" rows={1} value={draft} disabled={!usable} placeholder={lasso.snips.length?'补一句？不写也行':'问 Claude…'} enterKeyHint="send"
              onChange={event=>changeDraft(event.target.value)}
              onKeyDown={event=>{if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='m'){event.preventDefault();insert(INLINE);return;}if(event.key==='Enter'&&!event.shiftKey&&!event.nativeEvent.isComposing&&event.keyCode!==229){event.preventDefault();void send();}}}/>
            {chat.busy?<button type="button" className="send stop" onClick={()=>void act(chatApi.stop)} aria-label="停止" title="停止"><span aria-hidden="true"/></button>
              :<button type="submit" className="send" disabled={!usable||sending||(!draft.trim()&&!lasso.snips.length)} aria-label="发送" title="发送（Enter）"><Icon name="send" size={17}/></button>}
          </div>
          {error&&<p className="error" role="alert">{error}</p>}
        </form>}
        <div className="chat-bar">
          {ready&&<button type="button" className={`context-chip${attach?' on':''}`} aria-pressed={attach} onClick={()=>setAttach(old=>!old)} aria-label={attach?`附带当前页面：${label}`:'不附带当前页面'} title={attach?'附带当前页面，点一下取消':'不附带当前页面，点一下附带'}>{attach?label:'不附带页面'}</button>}
          <span className="chat-bar-gap"/>
          {ready&&<button type="button" className="icon-button" aria-pressed={math} onClick={toggleMath} aria-label="公式快捷栏" title="公式快捷栏"><Icon name="sigma" size={17}/></button>}
          {ready&&<LassoButton disabled={!usable} label="圈一块发给 Claude" onStart={()=>{if(!docked)onClose();}}/>}
          {ready&&<button type="button" className="icon-button" onClick={startNew} disabled={busy} aria-label="新对话" title="新对话"><Icon name="compose" size={17}/></button>}
          <div className="chat-more" ref={more}>
            <button type="button" className="icon-button" aria-label="更多" title="更多" aria-haspopup="menu" aria-expanded={menu} onClick={()=>setMenu(old=>!old)}>⋯{ready&&!chat.connected&&<i className="offline-dot" aria-hidden="true"/>}</button>
            {menu&&<div className="chat-menu" role="menu" aria-label="更多">
              <p className="chat-menu-info"><span className={`connection ${chat.connected?'online':''}`} aria-hidden="true"/>{chat.model??'Claude'}{chat.access==='lan'&&chat.device&&` · ${chat.device.name}`}<span className="sr-only">{chat.connected?'，已连接':'，正在连接'}</span></p>
              {ready&&<ModeItem mode={chat.mode} disabled={!usable} onChange={mode=>void act(()=>chatApi.setMode(mode))}/>}
              {ready&&<button type="button" role="menuitemcheckbox" aria-checked={sheetKind==='history'} onClick={()=>pick('history')}>历史对话</button>}
              {local&&<button type="button" role="menuitemcheckbox" aria-checked={sheetKind==='terminal'} onClick={()=>pick('terminal')}>终端</button>}
              {local&&<button type="button" role="menuitemcheckbox" aria-checked={sheetKind==='devices'} onClick={()=>pick('devices')}>设备</button>}
              {ready&&context.page==='lesson'&&<button type="button" role="menuitem" onClick={()=>{changeDraft('从这里开一条支线：');setAttach(true);setMenu(false);input.current?.focus();}}>从这里开支线</button>}
              {ready&&<a role="menuitem" href="/#/settings" onClick={()=>setMenu(false)}>授课设置</a>}
              {onSide&&<button type="button" role="menuitem" onClick={()=>{onSide(side==='left'?'right':'left');setMenu(false);}}>{side==='left'?'停靠到右边':'停靠到左边'}</button>}
            </div>}
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="收起侧边栏" title="收起"><Icon name="close" size={17}/></button>
        </div>
      </div>
    </aside></>;
}
