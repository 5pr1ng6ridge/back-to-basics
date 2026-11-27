// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { DeskShell, isLocalHost } from '../src/components/ChatPanel';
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
const base:ChatSnapshot={epoch:'e1',version:1,full:false,busy:false,phase:'idle',session_id:null,model:null,turns:0,items:[]};
const json=(value:unknown,status=200)=>Promise.resolve(new Response(JSON.stringify(value),{status}));
const transcript:ChatItem[]=[
  {id:'u1',v:1,kind:'user',text:'这页讲什么？',context:'逆矩阵 · 原书 p.88'},
  {id:'t1',v:2,kind:'tool',name:'mcp__plugin_study_study__page_text',label:'学习库 · page_text strang-ila',input:'{}',status:'done',result:'第 88 页'},
  {id:'a1',v:3,kind:'assistant',text:'讲 $A^{-1}$，见 [逆矩阵](node:inverse-matrix) 和 [p.88](cite:strang-ila/88)。'},
  {id:'p1',v:4,kind:'permission',tool:'Write',label:'写入 灵感碎片/a.md',description:'a.md',input:'{"content":"hi"}',status:'pending'},
];
let fetchMock:ReturnType<typeof vi.fn>;
function serve(chat:unknown,status=200) {
  fetchMock=vi.fn((url:string,init?:RequestInit)=>{
    if(url==='/api/chat')return json(chat,status);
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
  it('only offers the sidebar on this computer',()=>{
    expect(isLocalHost('127.0.0.1')&&isLocalHost('localhost')&&!isLocalHost('192.168.1.5')).toBe(true);
    serve({});render(<DeskShell hostname="192.168.1.5"><p>页面</p></DeskShell>);
    expect(screen.getByText('页面')).toBeTruthy();expect(screen.queryByRole('button',{name:'打开 Claude 侧边栏'})).toBeNull();
  });
});

describe('sidebar',()=>{
  it('shows the transcript with folded tools, links and a permission card, then answers it',async()=>{
    serve({...base,full:true,version:4,items:transcript,ready:true,root:'/vault',session_id:'s-1',model:'fake'});
    render(<DeskShell hostname="127.0.0.1"><p>页面</p></DeskShell>);
    fireEvent.click(screen.getByRole('button',{name:'打开 Claude 侧边栏'}));
    await screen.findByText('这页讲什么？');
    expect(screen.getByText('看着：逆矩阵 · 原书 p.88')).toBeTruthy();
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
    render(<DeskShell hostname="localhost"><p>页面</p></DeskShell>);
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
    render(<DeskShell hostname="localhost"><p>页面</p></DeskShell>);
    fireEvent.click(screen.getByRole('button',{name:'打开 Claude 侧边栏'}));
    expect((await screen.findByRole('alert')).textContent).toContain('只能在运行书桌的这台电脑上用');
    expect(screen.queryByRole('textbox',{name:'给 Claude 的消息'})).toBeNull();
    fireEvent.click(screen.getByRole('button',{name:'收起侧边栏'}));
    expect(screen.getByRole('button',{name:'打开 Claude 侧边栏'})).toBeTruthy();expect(localStorage.getItem('study-chat-open')).toBeNull();
  });
});
