// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { DeskShell, clampChatWidth } from '../src/components/ChatPanel';
import { askClaude } from '../src/lib/ask';
import { CHANGED_EVENT, mergeItems, type ChatItem, type ChatSnapshot } from '../src/lib/chat';
import { locate } from '../src/lib/deskContext';

class MockEventSource extends EventTarget {
  static instances:MockEventSource[]=[];
  onopen:(()=>void)|null=null;
  onerror:(()=>void)|null=null;
  close=vi.fn();
  constructor(public url:string){super();MockEventSource.instances.push(this);}
  emit(snapshot:Partial<ChatSnapshot>){this.dispatchEvent(new MessageEvent('chat',{data:JSON.stringify({...base,...snapshot})}));}
}
const base:ChatSnapshot={epoch:'e1',version:1,full:false,busy:false,phase:'idle',session_id:null,model:null,turns:0,mode:'auto',items:[]};
const json=(value:unknown,status=200)=>Promise.resolve(new Response(JSON.stringify(value),{status}));
const transcript:ChatItem[]=[
  {id:'u1',v:1,kind:'user',text:'这页讲什么？',context:'逆矩阵 · 原书 p.88'},
  {id:'t1',v:2,kind:'tool',name:'mcp__plugin_study_study__page_text',label:'学习库 · page_text strang-ila',input:'{}',status:'done',result:'第 88 页'},
  {id:'a1',v:3,kind:'assistant',text:'讲 $A^{-1}$，见 [逆矩阵](node:inverse-matrix) 和 [p.88](cite:strang-ila/88)。'},
  {id:'p1',v:4,kind:'permission',tool:'Write',label:'写入 灵感碎片/a.md',description:'a.md',input:'{"content":"hi"}',status:'pending'},
];
let fetchMock:ReturnType<typeof vi.fn>;
function serve(chat:unknown,status=200,extra:Record<string,(init?:RequestInit)=>Promise<Response>>={}) {
  fetchMock=vi.fn((url:string,init?:RequestInit)=>{
    if(url==='/api/chat')return json(chat,status);
    if(extra[url])return extra[url](init);
    if(init?.method==='POST')return json({ok:true,context:'书桌首页'});
    return json({error:'未知'},404);
  });
  vi.stubGlobal('fetch',fetchMock);
}
function posted(path:string) {
  const call=fetchMock.mock.calls.find(([url,init])=>url===path&&(init as RequestInit|undefined)?.method==='POST');
  return call?JSON.parse(String((call[1] as RequestInit).body)):undefined;
}
beforeEach(()=>{MockEventSource.instances=[];vi.stubGlobal('EventSource',MockEventSource);});
afterEach(()=>{cleanup();vi.unstubAllGlobals();localStorage.clear();window.history.replaceState(null,'','/');});

describe('chat state',()=>{
  it('replaces on a full snapshot and merges a delta in place',()=>{
    const items=transcript.slice(0,3);
    expect(mergeItems(items,{...base,full:true,items:[transcript[0]]})).toEqual([transcript[0]]);
    const updated={...transcript[2],v:5,text:'改过'} as ChatItem;
    const merged=mergeItems(items,{...base,items:[updated,transcript[3]]});
    expect(merged.map(item=>item.id)).toEqual(['u1','t1','a1','p1']);expect((merged[2] as {text:string}).text).toBe('改过');
    expect(mergeItems(items,{...base,items:[]})).toBe(items);
  });
  it('reads the page the learner is on from the address',()=>{
    expect(locate({pathname:'/c/strang-ila/',hash:'#/lesson/u2.5'})).toEqual({page:'lesson',course:'strang-ila',unit:'u2.5'});
    expect(locate({pathname:'/c/strang-ila/',hash:'#/outline'})).toEqual({page:'outline',course:'strang-ila'});
    expect(locate({pathname:'/',hash:'#/node/f-20261125-1'})).toEqual({page:'node',node:'f-20261125-1'});
    expect(locate({pathname:'/',hash:'#/graph?at=inverse-matrix'})).toEqual({page:'graph',at:'inverse-matrix'});
    expect(locate({pathname:'/',hash:''})).toEqual({page:'home'});
  });
});

describe('sidebar',()=>{
  it('shows the transcript with folded tools, links and a permission card, then answers it',async()=>{
    serve({...base,full:true,version:4,items:transcript,ready:true,root:'/vault',session_id:'s-1',model:'fake'});
    render(<DeskShell><p>页面</p></DeskShell>);
    fireEvent.click(screen.getByRole('button',{name:'打开 Claude 侧边栏'}));
    await screen.findByText('这页讲什么？');
    expect(screen.getByText('这页讲什么？').closest('.chat-user')?.getAttribute('title')).toBe('看着：逆矩阵 · 原书 p.88');
    expect(screen.getByText('学习库 · page_text strang-ila')).toBeTruthy();
    expect(screen.getByRole('link',{name:'逆矩阵'}).getAttribute('href')).toBe('/#/node/inverse-matrix');
    expect(screen.getByRole('link',{name:'p.88'}).getAttribute('href')).toBe('/api/cite/strang-ila/88');
    expect(document.querySelector('.chat-assistant .katex')).toBeTruthy();
    expect(screen.getByText('写入 灵感碎片/a.md')).toBeTruthy();expect(screen.queryByRole('button',{name:'以后都允许'})).toBeNull();
    fireEvent.click(screen.getByRole('button',{name:'允许'}));
    await waitFor(()=>expect(posted('/api/chat/decide')).toEqual({id:'p1',decision:'allow'}));
    const events=MockEventSource.instances[0];expect(events.url).toBe('/api/chat/events');
    act(()=>events.emit({version:6,items:[{...transcript[3],v:6,status:'allowed'} as ChatItem,{id:'a2',v:5,kind:'assistant',text:'写好了',streaming:true}]}));
    expect(screen.getByText('已允许这一次')).toBeTruthy();expect(screen.getByText('写好了')).toBeTruthy();
    expect(screen.queryByRole('button',{name:'允许'})).toBeNull();
  });
  it('sends what was typed with the current page, and tells pages to refresh when the turn ends',async()=>{
    window.history.replaceState(null,'','/#/node/inverse-matrix');
    serve({...base,full:true,ready:true,root:'/vault'});
    const changed=vi.fn();window.addEventListener(CHANGED_EVENT,changed);
    render(<DeskShell><p>页面</p></DeskShell>);
    fireEvent.click(screen.getByRole('button',{name:'打开 Claude 侧边栏'}));
    const box=await screen.findByRole('textbox',{name:'给 Claude 的消息'});
    await waitFor(()=>expect((box as HTMLTextAreaElement).disabled).toBe(false));
    fireEvent.change(box,{target:{value:'记一下：逆矩阵像撤销'}});
    expect(localStorage.getItem('study-chat-draft')).toBe('记一下：逆矩阵像撤销');
    fireEvent.keyDown(box,{key:'Enter'});
    await waitFor(()=>expect(posted('/api/chat/send')).toEqual({text:'记一下：逆矩阵像撤销',context:{page:'node',node:'inverse-matrix'}}));
    await waitFor(()=>expect((box as HTMLTextAreaElement).value).toBe(''));expect(localStorage.getItem('study-chat-draft')).toBeNull();
    const events=MockEventSource.instances[0];
    act(()=>events.emit({version:2,busy:true,phase:'thinking',items:[{id:'u1',v:2,kind:'user',text:'记一下：逆矩阵像撤销'}]}));
    expect(screen.getByRole('status').textContent).toContain('正在思考');expect(screen.getByRole('button',{name:'停止'})).toBeTruthy();
    expect(changed).not.toHaveBeenCalled();
    act(()=>events.emit({version:3,busy:false,items:[{id:'a1',v:3,kind:'assistant',text:'记下了'}]}));
    expect(changed).toHaveBeenCalledOnce();window.removeEventListener(CHANGED_EVENT,changed);
    fireEvent.click(screen.getByRole('button',{name:/附带/}));
    fireEvent.change(box,{target:{value:'不带页面'}});fireEvent.click(screen.getByRole('button',{name:'发送'}));
    await waitFor(()=>expect(fetchMock.mock.calls.filter(([url])=>url==='/api/chat/send').length).toBe(2));
    expect(JSON.parse(String((fetchMock.mock.calls.filter(([url])=>url==='/api/chat/send')[1][1] as RequestInit).body))).toEqual({text:'不带页面',context:null});
  });
  it('explains why it is unavailable from another device',async()=>{
    serve({error:'只能在这台电脑上用',local_only:true},403);
    render(<DeskShell><p>页面</p></DeskShell>);
    fireEvent.click(screen.getByRole('button',{name:'打开 Claude 侧边栏'}));
    expect((await screen.findByRole('alert')).textContent).toContain('这个地址用不了侧边栏');
    expect(screen.queryByRole('textbox',{name:'给 Claude 的消息'})).toBeNull();
    fireEvent.click(screen.getByRole('button',{name:'收起侧边栏'}));
    expect(screen.getByRole('button',{name:'打开 Claude 侧边栏'})).toBeTruthy();expect(localStorage.getItem('study-chat-open')).toBeNull();
  });
  it('switches between running on its own and asking first',async()=>{
    serve({...base,full:true,ready:true,root:'/vault',access:'local',device:null});
    render(<DeskShell><p>页面</p></DeskShell>);
    fireEvent.click(screen.getByRole('button',{name:'打开 Claude 侧边栏'}));
    await screen.findByRole('textbox',{name:'给 Claude 的消息'});
    fireEvent.click(screen.getByRole('button',{name:'更多'}));
    const toggle=await screen.findByRole('menuitemcheckbox',{name:'自动执行'});
    expect(toggle.getAttribute('aria-checked')).toBe('true');
    fireEvent.click(toggle);
    await waitFor(()=>expect(posted('/api/chat/mode')).toEqual({mode:'ask'}));
    act(()=>MockEventSource.instances[0].emit({version:2,mode:'ask',items:[{id:'n1',v:2,kind:'notice',text:'已切换为逐次询问：需要授权的操作会先问你。',tone:'info'}]}));
    expect(screen.getByRole('menuitemcheckbox',{name:'自动执行'}).getAttribute('aria-checked')).toBe('false');
    expect(screen.getByText('已切换为逐次询问：需要授权的操作会先问你。')).toBeTruthy();
  });
  it('asks an unpaired device for the code, then opens the conversation',async()=>{
    let paired=false;
    fetchMock=vi.fn((url:string,init?:RequestInit)=>{
      if(url==='/api/chat')return paired?json({...base,full:true,ready:true,root:'/vault',access:'lan',device:{id:'d1',name:'iPad'}}):json({error:'这台设备还没配对。',pair:true},401);
      if(url==='/api/pair'){const body=JSON.parse(String(init?.body));if(body.code!=='123456')return json({error:'配对码不对，还能再试 4 次。'},400);paired=true;return json({ok:true,device:{id:'d1',name:body.name}});}
      return json({error:'未知'},404);
    });
    vi.stubGlobal('fetch',fetchMock);
    render(<DeskShell><p>页面</p></DeskShell>);
    fireEvent.click(screen.getByRole('button',{name:'打开 Claude 侧边栏'}));
    const code=await screen.findByRole('textbox',{name:'配对码'});
    expect(screen.queryByRole('textbox',{name:'给 Claude 的消息'})).toBeNull();
    fireEvent.change(code,{target:{value:'111 111'}});fireEvent.change(screen.getByRole('textbox',{name:'设备名称'}),{target:{value:'书房 iPad'}});
    fireEvent.click(screen.getByRole('button',{name:'配对'}));
    expect((await screen.findByRole('alert')).textContent).toContain('还能再试 4 次');
    fireEvent.change(code,{target:{value:'123456'}});fireEvent.click(screen.getByRole('button',{name:'配对'}));
    await screen.findByRole('textbox',{name:'给 Claude 的消息'});
    expect(posted('/api/pair')).toEqual({code:'111111',name:'书房 iPad'});
    fireEvent.click(screen.getByRole('button',{name:'更多'}));
    expect(screen.getByText('Claude · iPad')).toBeTruthy();
    expect(screen.queryByRole('menuitemcheckbox',{name:'设备'})).toBeNull();expect(screen.queryByRole('menuitemcheckbox',{name:'终端'})).toBeNull();
  });
  it('lets the computer show a pairing code and remove a device',async()=>{
    let devices=[{id:'d1',name:'iPad',last_seen:'2026-11-30T05:00:00-08:00',last_ip:'192.168.1.50'}],expires:number|null=null;
    serve({...base,full:true,ready:true,root:'/vault',access:'local',device:null},200,{
      '/api/devices':()=>json({devices,code_expires_in:expires,urls:['http://192.168.1.46:4698/'],listening:'0.0.0.0'}),
      '/api/devices/code':()=>{expires=300;return json({code:'482913',expires_in:300});},
      '/api/devices/remove':init=>{const id=JSON.parse(String(init?.body)).id;devices=devices.filter(d=>d.id!==id);return json({ok:true});},
    });
    render(<DeskShell><p>页面</p></DeskShell>);
    fireEvent.click(screen.getByRole('button',{name:'打开 Claude 侧边栏'}));
    fireEvent.click(await screen.findByRole('button',{name:'更多'}));
    fireEvent.click(screen.getByRole('menuitemcheckbox',{name:'设备'}));
    expect(screen.queryByRole('menu')).toBeNull();
    expect(await screen.findByText('http://192.168.1.46:4698/')).toBeTruthy();
    expect(screen.getByText('iPad')).toBeTruthy();
    fireEvent.click(screen.getByRole('button',{name:'配对新设备'}));
    expect((await screen.findByLabelText('配对码 4 8 2 9 1 3')).textContent).toBe('482 913');
    fireEvent.click(screen.getByRole('button',{name:'移除'}));
    fireEvent.click(screen.getByRole('button',{name:'确认移除'}));
    await waitFor(()=>expect(posted('/api/devices/remove')).toEqual({id:'d1'}));
    expect(await screen.findByText('还没有配对的设备。')).toBeTruthy();
  });
  it('opens with a prompt handed over from a button elsewhere on the desk',async()=>{
    serve({...base,full:true,ready:true,root:'/vault',access:'local',device:null});
    render(<DeskShell><p>页面</p></DeskShell>);
    act(()=>askClaude('开始今天的复习。'));
    expect(((await screen.findByRole('textbox',{name:'给 Claude 的消息'})) as HTMLTextAreaElement).value).toBe('开始今天的复习。');
    act(()=>askClaude('帮我把待归位的碎片归位。'));
    expect((screen.getByRole('textbox',{name:'给 Claude 的消息'}) as HTMLTextAreaElement).value).toBe('帮我把待归位的碎片归位。');
  });
  it('resizes the docked sidebar from its edge and remembers the width',async()=>{
    vi.stubGlobal('matchMedia',(query:string)=>({matches:query.includes('min-width'),addEventListener(){},removeEventListener(){}}));
    vi.stubGlobal('innerWidth',1600);
    expect(clampChatWidth(200,1600)).toBe(320);expect(clampChatWidth(900,1600)).toBe(760);expect(clampChatWidth(700,1100)).toBe(540);
    serve({...base,full:true,ready:true,root:'/vault',access:'local',device:null});
    const {container}=render(<DeskShell><p>页面</p></DeskShell>);
    fireEvent.click(screen.getByRole('button',{name:'打开 Claude 侧边栏'}));
    const edge=await screen.findByRole('separator',{name:'调整侧边栏宽度'});
    const shell=container.querySelector('.desk-shell') as HTMLElement,start=Number(edge.getAttribute('aria-valuenow'));
    expect(shell.className).toContain('chat-docked');expect(shell.style.getPropertyValue('--chat-width')).toBe(`${start}px`);
    fireEvent.keyDown(edge,{key:'ArrowLeft'});
    expect(shell.style.getPropertyValue('--chat-width')).toBe(`${start+24}px`);expect(localStorage.getItem('study-chat-width')).toBe(String(start+24));
    fireEvent.pointerDown(edge,{clientX:1000});fireEvent.pointerMove(edge,{clientX:900});fireEvent.pointerUp(edge);
    expect(shell.style.getPropertyValue('--chat-width')).toBe(`${start+124}px`);
    fireEvent.keyDown(edge,{key:'End'});expect(edge.getAttribute('aria-valuenow')).toBe('760');
    fireEvent.click(edge);fireEvent.click(edge);expect(edge.getAttribute('aria-valuenow')).toBe(String(start));expect(localStorage.getItem('study-chat-width')).toBeNull();
  });
  it('has no title bar: every control sits in one row under the message box',async()=>{
    serve({...base,full:true,ready:true,root:'/vault',access:'local',device:null,model:'fake'});
    const {container}=render(<DeskShell><p>页面</p></DeskShell>);
    fireEvent.click(screen.getByRole('button',{name:'打开 Claude 侧边栏'}));
    await screen.findByRole('textbox',{name:'给 Claude 的消息'});
    expect(container.querySelector('aside.chat-panel h2')).toBeNull();
    const bar=container.querySelector('.chat-bar') as HTMLElement;
    for(const name of ['新对话','更多','收起侧边栏'])expect(bar.contains(screen.getByRole('button',{name}))).toBe(true);
    // 自动执行 sits in the ⋯ menu, not in the bar.
    expect(screen.queryByRole('switch')).toBeNull();expect(screen.queryByRole('menuitemcheckbox',{name:'自动执行'})).toBeNull();
    expect(bar.contains(screen.getByRole('button',{name:/^附带当前页面/}))).toBe(true);
    // The menu shows the model, opens 终端 above the box, and Escape closes only the menu.
    fireEvent.click(screen.getByRole('button',{name:'更多'}));
    expect(screen.getByRole('menu').textContent).toContain('fake');
    fireEvent.keyDown(document,{key:'Escape'});
    expect(screen.queryByRole('menu')).toBeNull();expect(container.querySelector('aside.chat-panel')).toBeTruthy();
    fireEvent.click(screen.getByRole('button',{name:'更多'}));
    fireEvent.click(screen.getByRole('menuitemcheckbox',{name:'终端'}));
    expect(container.querySelector('.chat-sheet .chat-terminal')).toBeTruthy();
    fireEvent.click(screen.getByRole('button',{name:'收起'}));
    expect(container.querySelector('.chat-sheet')).toBeNull();
  });
  it('docks on the left when asked, remembers it, and widens from its right edge',async()=>{
    vi.stubGlobal('matchMedia',(query:string)=>({matches:query.includes('min-width'),addEventListener(){},removeEventListener(){}}));
    vi.stubGlobal('innerWidth',1600);
    serve({...base,full:true,ready:true,root:'/vault',access:'local',device:null});
    const first=render(<DeskShell><p>页面</p></DeskShell>);
    fireEvent.click(screen.getByRole('button',{name:'打开 Claude 侧边栏'}));
    fireEvent.click(await screen.findByRole('button',{name:'更多'}));
    fireEvent.click(screen.getByRole('menuitem',{name:'停靠到左边'}));
    expect(localStorage.getItem('study-chat-side')).toBe('left');
    expect((first.container.querySelector('.desk-shell') as HTMLElement).className).toContain('chat-left');
    first.unmount();
    const {container}=render(<DeskShell><p>页面</p></DeskShell>);
    const shell=container.querySelector('.desk-shell') as HTMLElement;
    expect(shell.className).toContain('chat-left');expect(container.querySelector('aside.chat-panel')?.className).toContain('left');
    const edge=await screen.findByRole('separator',{name:'调整侧边栏宽度'}),start=Number(edge.getAttribute('aria-valuenow'));
    fireEvent.keyDown(edge,{key:'ArrowRight'});expect(edge.getAttribute('aria-valuenow')).toBe(String(start+24));
    fireEvent.pointerDown(edge,{clientX:500});fireEvent.pointerMove(edge,{clientX:600});fireEvent.pointerUp(edge);
    expect(edge.getAttribute('aria-valuenow')).toBe(String(start+124));
    fireEvent.click(screen.getByRole('button',{name:'更多'}));
    fireEvent.click(screen.getByRole('menuitem',{name:'停靠到右边'}));
    expect(localStorage.getItem('study-chat-side')).toBeNull();expect(shell.className).not.toContain('chat-left');
  });
  it('starts a track from the lesson the learner is reading',async()=>{
    window.history.replaceState(null,'','/c/strang-ila/#/lesson/u2.5');
    serve({...base,full:true,ready:true,root:'/vault',access:'local',device:null});
    render(<DeskShell><p>页面</p></DeskShell>);
    fireEvent.click(screen.getByRole('button',{name:'打开 Claude 侧边栏'}));
    fireEvent.click(await screen.findByRole('button',{name:'更多'}));
    fireEvent.click(screen.getByRole('menuitem',{name:'从这里开支线'}));
    expect((screen.getByRole('textbox',{name:'给 Claude 的消息'}) as HTMLTextAreaElement).value).toBe('从这里开一条支线：');
    expect(screen.getByRole('button',{name:/^附带当前页面/}).getAttribute('aria-pressed')).toBe('true');
    expect(screen.queryByRole('menu')).toBeNull();
  });
  it('does not offer a track outside lessons',async()=>{
    serve({...base,full:true,ready:true,root:'/vault',access:'local',device:null});
    render(<DeskShell><p>页面</p></DeskShell>);
    fireEvent.click(screen.getByRole('button',{name:'打开 Claude 侧边栏'}));
    fireEvent.click(await screen.findByRole('button',{name:'更多'}));
    expect(screen.queryByRole('menuitem',{name:'从这里开支线'})).toBeNull();
  });
});
