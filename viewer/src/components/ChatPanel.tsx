import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { chatApi, useChat, type ChatItem, type Decision, type Phase, type PermissionItem, type ToolItem } from '../lib/chat';
import { citeHandler, contextLabel, deskContext, locate, type DeskContext } from '../lib/deskContext';
import { LessonContext, Markdown } from './Markdown';

const OPEN_KEY='study-chat-open',DRAFT_KEY='study-chat-draft';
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

// The hosted session can run commands, so the server only answers this computer; other devices don't see the launcher.
export function isLocalHost(hostname:string):boolean {return ['localhost','127.0.0.1','[::1]','::1'].includes(hostname);}
// Every desk page sits in this shell: the Claude sidebar docks on the right on wide screens, slides over on narrow ones.
export function DeskShell({children,hostname=window.location.hostname}:{children:ReactNode;hostname?:string}) {
  const [open,setOpen]=useState(()=>stored(OPEN_KEY)==='1'),wide=useWide();
  const toggle=useCallback((next:boolean)=>{setOpen(next);store(OPEN_KEY,next?'1':'');},[]);
  if(!isLocalHost(hostname))return <div className="desk-shell">{children}</div>;
  return <div className={`desk-shell${open&&wide?' chat-docked':''}`}>{children}
    {open?<ChatPanel docked={wide} onClose={()=>toggle(false)}/>
      :<button type="button" className="chat-launcher" onClick={()=>toggle(true)} aria-label="打开 Claude 侧边栏"><span aria-hidden="true" className="chat-glyph"/>问 Claude</button>}
  </div>;
}

const phases:Record<Phase,string>={idle:'',starting:'正在接通 Claude',thinking:'正在思考',writing:'正在回答',tool:'正在动手',permission:'等你决定是否允许'};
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

export function ChatPanel({docked,onClose}:{docked:boolean;onClose:()=>void}) {
  const chat=useChat(true);
  const [draft,setDraft]=useState(()=>stored(DRAFT_KEY)),[sending,setSending]=useState(false),[error,setError]=useState('');
  const [attach,setAttach]=useState(true),[selection,setSelection]=useState(''),[label,setLabel]=useState(''),[context,setContext]=useState<DeskContext>(()=>locate());
  const [terminal,setTerminal]=useState(false),[confirmNew,setConfirmNew]=useState(false);
  const panel=useRef<HTMLElement>(null),log=useRef<HTMLDivElement>(null),input=useRef<HTMLTextAreaElement>(null),stick=useRef(true);
  const changeDraft=(value:string)=>{setDraft(value);store(DRAFT_KEY,value);};
  useEffect(()=>{input.current?.focus();},[]);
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
  useEffect(()=>{if(!confirmNew)return;const timer=setTimeout(()=>setConfirmNew(false),4000);return ()=>clearTimeout(timer);},[confirmNew]);
  useLayoutEffect(()=>{if(stick.current&&log.current)log.current.scrollTop=log.current.scrollHeight;},[chat.items,chat.phase,chat.status]);

  async function send(value=draft) {
    const text=value.trim();
    if(!text||chat.busy||sending||chat.status!=='ready')return;
    setSending(true);setError('');stick.current=true;
    try {
      await chatApi.send(text,attach?deskContext(selection):selection?{selection:selection.trim()}:null);
      changeDraft('');setSelection('');setTerminal(false);
    } catch(e) {setError((e as Error).message);}
    finally {setSending(false);}
  }
  async function act(action:()=>Promise<unknown>) {
    setError('');
    try {await action();} catch(e) {setError((e as Error).message);}
  }
  function startNew() {
    if(!confirmNew&&chat.items.length){setConfirmNew(true);return;}
    setConfirmNew(false);setTerminal(false);void act(chatApi.reset);
  }

  const busy=chat.busy||sending,usable=chat.status==='ready'&&chat.ready;
  const body=chat.status==='local-only'
    ?<div className="chat-empty" role="alert"><p><strong>只能在运行书桌的这台电脑上用。</strong></p><p>侧边栏里的 Claude 能读写学习库、运行命令，所以不对局域网开放。在那台电脑上用 <code>http://127.0.0.1</code> 或 <code>localhost</code> 打开书桌即可。</p></div>
    :chat.status==='error'?<div className="chat-empty" role="alert"><p>侧边栏没能连上书桌：{chat.error}</p><p><button type="button" onClick={chat.retry}>重试</button></p></div>
    :chat.status==='loading'?<p className="chat-empty muted">正在打开…</p>
    :<>{!chat.ready&&<p className="chat-banner" role="alert">没找到 <code>claude</code> 命令。装好 Claude Code 后重启书桌，或用环境变量 <code>STUDY_CLAUDE</code> 指定它的路径。</p>}
      {chat.items.length===0?<div className="chat-empty"><p>在这里直接问 Claude。它知道你正在读哪一页、原书翻到哪、选中了哪段文字，回答里的笔记和页码都能点开。</p>
        <ul className="chat-suggestions">{suggestions(context).map(text=><li key={text}><button type="button" disabled={!usable} onClick={()=>{changeDraft(text);input.current?.focus();}}>{text}</button></li>)}</ul></div>
      :rows(chat.items).map(row=>row.kind==='tools'?<ToolList key={row.id} items={row.items}/>
        :row.kind==='user'?<div key={row.id} className="chat-user"><p>{row.text}</p>{row.context&&<small>看着：{row.context}</small>}</div>
        :row.kind==='assistant'?<div key={row.id} className={`chat-assistant lesson${row.streaming?' streaming':''}`}><Markdown chat text={row.text}/></div>
        :row.kind==='permission'?<PermissionCard key={row.id} item={row} onDecide={(id,decision)=>void act(()=>chatApi.decide(id,decision))}/>
        :<p key={row.id} className={`chat-notice${row.tone==='error'?' error':''}`} role={row.tone==='error'?'alert':undefined}>{row.text}</p>)}
      {chat.busy&&<p className="chat-phase" role="status"><span className="dots" aria-hidden="true"/>{phases[chat.phase]||'正在处理'}</p>}</>;

  return <>{!docked&&<div className="chat-backdrop" onClick={onClose} aria-hidden="true"/>}
    <aside ref={panel} className={`chat-panel ${docked?'docked':'overlay'}`} role={docked?'complementary':'dialog'} aria-modal={docked?undefined:true} aria-labelledby="chat-title">
      <header className="chat-head">
        <div className="chat-title"><span className={`connection ${chat.connected?'online':''}`} aria-hidden="true"/><h2 id="chat-title">Claude</h2>{chat.model&&<small title="当前模型">{chat.model}</small>}</div>
        <div className="chat-tools-bar">
          <button type="button" onClick={startNew} disabled={busy||chat.status!=='ready'}>{confirmNew?'确认新建？':'新对话'}</button>
          <button type="button" aria-pressed={terminal} onClick={()=>setTerminal(old=>!old)} disabled={chat.status!=='ready'}>终端</button>
          <button type="button" className="icon-button" onClick={onClose} aria-label="收起侧边栏" title="收起">×</button>
        </div>
      </header>
      {terminal&&<TerminalNote sessionId={chat.sessionId} root={chat.root} busy={chat.busy}/>}
      <div className="chat-log" ref={log} role="log" aria-busy={chat.busy} onScroll={event=>{const el=event.currentTarget;stick.current=el.scrollHeight-el.scrollTop-el.clientHeight<60;}}>
        <LessonContext value={{unit:'',openCite,citeHref:citeHandler()?undefined:citePageHref}}>{body}</LessonContext>
      </div>
      {chat.status!=='local-only'&&<form className="chat-compose" onSubmit={event=>{event.preventDefault();void send();}}>
        <div className="chat-context">
          <button type="button" className={`context-chip${attach?' on':''}`} aria-pressed={attach} onClick={()=>setAttach(old=>!old)} title={attach?'点一下就不附带当前页面':'点一下附带当前页面'}>{attach?`附带：${label}`:'不附带当前页面'}</button>
          {selection&&<span className="context-chip on selection" title={selection}>引用选中：{selection.length>24?selection.slice(0,24)+'…':selection}<button type="button" aria-label="不引用选中的文字" onClick={()=>setSelection('')}>×</button></span>}
        </div>
        <textarea ref={input} aria-label="给 Claude 的消息" rows={3} value={draft} disabled={!usable} placeholder="问点什么，或者说「记一下：…」"
          onChange={event=>changeDraft(event.target.value)}
          onKeyDown={event=>{if(event.key==='Enter'&&!event.shiftKey&&!event.nativeEvent.isComposing&&event.keyCode!==229){event.preventDefault();void send();}}}/>
        {error&&<p className="error" role="alert">{error}</p>}
        <div className="chat-actions"><span className="hint">Enter 发送 · Shift + Enter 换行</span>
          {chat.busy?<button type="button" onClick={()=>void act(chatApi.stop)}>停止</button>
            :<button type="submit" className="primary" disabled={!usable||sending||!draft.trim()}>{sending?'正在发…':'发送'}</button>}
        </div>
      </form>}
    </aside></>;
}
