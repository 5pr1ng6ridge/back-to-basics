// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { DeskShell } from '../src/components/ChatPanel';
import { LessonContinue, nextStep } from '../src/components/LessonContinue';
import { Question } from '../src/widgets/Questions';
import { LessonContext } from '../src/components/Markdown';
import { SettingsView } from '../src/components/SettingsView';
import type { TeachingSettings } from '../src/lib/teaching';
import type { CourseData, Unit } from '../src/lib/types';

class MockEventSource extends EventTarget {
  static instances:MockEventSource[]=[];
  onopen:(()=>void)|null=null;onerror:(()=>void)|null=null;close=vi.fn();
  constructor(public url:string){super();MockEventSource.instances.push(this);}
  emit(snapshot:object){this.dispatchEvent(new MessageEvent('chat',{data:JSON.stringify({...base,...snapshot})}));}
}
const base={epoch:'e1',version:1,full:false,busy:false,phase:'idle',session_id:null,model:null,turns:0,mode:'auto',items:[]};
const json=(value:unknown,status=200)=>Promise.resolve(new Response(JSON.stringify(value),{status}));
let fetchMock:ReturnType<typeof vi.fn>;
const posts=(path:string)=>fetchMock.mock.calls.filter(([url,init])=>url===path&&(init as RequestInit|undefined)?.method==='POST').map(call=>JSON.parse(String((call[1] as RequestInit).body)));
const unit=(id:string,state:Unit['state'],has_lesson=true,mode='learn'):Unit=>({id,title:`单元${id}`,chapter:'第1章',state,has_lesson,mode});
const data:CourseData={course:{id:'ila',title:'线性代数',materials:[],teaching:{mode:'interactive',modes:[{id:'interactive',name:'互动',hint:'一步一停'},{id:'lecture',name:'讲座',hint:'一次讲完'}]}},units:[unit('u1','active')],bookmark:{unit:'u1'}};
const wide=(matches:boolean)=>vi.stubGlobal('matchMedia',(query:string)=>({matches:matches&&query.includes('min-width'),addEventListener(){},removeEventListener(){}}));
beforeEach(()=>{MockEventSource.instances=[];vi.stubGlobal('EventSource',MockEventSource);window.history.replaceState(null,'','/c/ila/#/lesson/u1');});
afterEach(()=>{cleanup();vi.unstubAllGlobals();localStorage.clear();window.history.replaceState(null,'','/');});

describe('what comes after a lesson',()=>{
  it('continues the lesson in progress, and names it when the bookmark is elsewhere',()=>{
    expect(nextStep([unit('u1','active')],'u1',{unit:'u1'})?.text).toBe('继续');
    expect(nextStep([unit('u1','active'),unit('u2','active')],'u1',{unit:'u2'})?.text).toBe('继续学「单元u1」。');
  });
  it('starts the next unwritten unit once this one is done, and leaves written ones to the pager',()=>{
    expect(nextStep([unit('u1','done'),unit('u2','ready',false,'skip'),unit('u3','ready',false)],'u1',null)).toEqual({label:'开始下一节：单元u3',text:'开始下一节「单元u3」。'});
    expect(nextStep([unit('u1','done'),unit('u2','ready')],'u1',null)).toBeNull();
    expect(nextStep([unit('u1','done'),unit('u2','locked',false)],'u1',null)).toBeNull();
    expect(nextStep([unit('u1','done')],'u1',null)).toBeNull();
  });
});

describe('继续 button',()=>{
  function serve(send:()=>Promise<Response>,busy=true) {
    fetchMock=vi.fn((url:string)=>url==='/api/chat'?json({...base,full:true,busy,phase:busy?'thinking':'idle',ready:true,root:'/vault',access:'local',device:null}):url==='/api/chat/send'?send():json({ok:true}));
    vi.stubGlobal('fetch',fetchMock);
  }
  it('sends straight away and opens the docked sidebar on a wide screen',async()=>{
    wide(true);serve(()=>json({ok:true,context:'单元u1'}));
    render(<DeskShell><LessonContinue data={data} unit="u1"/></DeskShell>);
    expect(fetchMock).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button',{name:'继续'}));
    await screen.findByRole('textbox',{name:'给 Claude 的消息'});
    expect(posts('/api/chat/send')).toEqual([{text:'继续',context:{page:'lesson',course:'ila',unit:'u1'}}]);
    // The stream opens after the panel's first snapshot request, which can land after the box renders.
    await waitFor(()=>expect(MockEventSource.instances).toHaveLength(1));
  });
  it('keeps the lesson in view on a narrow screen and says when Claude has answered',async()=>{
    wide(false);serve(()=>json({ok:true,context:'单元u1'}));
    render(<DeskShell><LessonContinue data={data} unit="u1"/></DeskShell>);
    fireEvent.click(screen.getByRole('button',{name:'继续'}));
    const working=await screen.findByRole('button',{name:'正在思考'}) as HTMLButtonElement;
    expect(working.disabled).toBe(true);expect(document.querySelector('.chat-panel')).toBeNull();
    act(()=>MockEventSource.instances[0].emit({version:2,busy:false}));
    expect((await screen.findByRole('button',{name:'继续'}) as HTMLButtonElement).disabled).toBe(false);
    await waitFor(()=>expect(MockEventSource.instances[0].close).toHaveBeenCalled());
    fireEvent.click(screen.getByRole('button',{name:'Claude 回复了，看对话'}));
    expect(document.querySelector('.chat-panel')).toBeTruthy();
  });
  it('explains a refusal and opens pairing on an unpaired device',async()=>{
    wide(false);serve(()=>json({error:'Claude 还在回答上一句。'},409));
    const first=render(<DeskShell><LessonContinue data={data} unit="u1"/></DeskShell>);
    fireEvent.click(screen.getByRole('button',{name:'继续'}));
    expect((await screen.findByRole('alert')).textContent).toBe('Claude 还在回答上一句。');
    first.unmount();
    fetchMock=vi.fn(()=>json({error:'这台设备还没配对。',pair:true},401));vi.stubGlobal('fetch',fetchMock);
    render(<DeskShell><LessonContinue data={data} unit="u1"/></DeskShell>);
    fireEvent.click(screen.getByRole('button',{name:'继续'}));
    expect(await screen.findByRole('textbox',{name:'配对码'})).toBeTruthy();
  });
  it('hands in a typed answer first, and does not continue when that fails',async()=>{
    wide(false);let attempts=0;const order:string[]=[];
    fetchMock=vi.fn((url:string)=>{
      if(url==='api/attempt'){order.push('answer');return ++attempts===1?json({error:'坏了'},500):json({verdict:'pending',detail:null});}
      if(url==='/api/chat/send'){order.push('continue');return json({ok:true});}
      return json({...base,full:true,ready:true,root:'/vault',access:'local',device:null});
    });
    vi.stubGlobal('fetch',fetchMock);
    render(<DeskShell><LessonContext value={{unit:'u1',openCite:()=>{}}}><Question data={{v:1,id:'q1',kind:'text',prompt:'为什么？'}}/></LessonContext><LessonContinue data={data} unit="u1"/></DeskShell>);
    fireEvent.change(screen.getByRole('textbox',{name:'你的答案'}),{target:{value:'因为第一列是 0'}});
    fireEvent.click(screen.getByRole('button',{name:'继续'}));
    expect(await screen.findByText(/有一道题没交上/)).toBeTruthy();expect(order).toEqual(['answer']);
    fireEvent.click(screen.getByRole('button',{name:'继续'}));
    await waitFor(()=>expect(order).toEqual(['answer','answer','continue']));
    expect(posts('api/attempt')[1]).toEqual({unit:'u1',item:'q1',kind:'text',answer:'因为第一列是 0'});
    fireEvent.click(await screen.findByRole('button',{name:'继续'}));
    await waitFor(()=>expect(order).toEqual(['answer','answer','continue','continue']));
  });
  it('changes how the course is taught next to the button',async()=>{
    wide(false);serve(()=>json({ok:true}));
    render(<DeskShell><LessonContinue data={data} unit="u1"/></DeskShell>);
    fireEvent.change(screen.getByRole('combobox',{name:'授课模式'}),{target:{value:'lecture'}});
    await waitFor(()=>expect(posts('/api/teaching/course')).toEqual([{course:'ila',mode:'lecture'}]));
  });
});

describe('settings',()=>{
  const limits={main:8000,prompt:6000,name:20,hint:60};
  let state:TeachingSettings;
  beforeEach(()=>{
    state={main:{text:'默认守则',edited:false},default:'interactive',limits,modes:[{id:'interactive',name:'互动',hint:'一步一停',prompt:'一步一步',builtin:true,edited:false},{id:'lecture',name:'讲座',hint:'一次讲完',prompt:'讲完再出题',builtin:true,edited:true}]};
    fetchMock=vi.fn((url:string,init?:RequestInit)=>{
      const body=init?.body?JSON.parse(String(init.body)):null;
      if(url==='/api/teaching/main')state={...state,main:{text:body.text??'默认守则',edited:body.text!==null}};
      if(url==='/api/teaching/mode'&&!body.id){state={...state,modes:[...state.modes,{...body,id:'m-1',builtin:false,edited:false}]};return json({...state,saved:'m-1'});}
      if(url==='/api/teaching/remove')state={...state,modes:state.modes.filter(m=>m.id!==body.id)};
      return json(state);
    });
    vi.stubGlobal('fetch',fetchMock);
  });
  it('edits the main prompt, keeps it while looking elsewhere, and restores the default after a second tap',async()=>{
    render(<SettingsView/>);
    const box=await screen.findByRole('textbox',{name:'主提示词'}) as HTMLTextAreaElement;
    expect(box.value).toBe('默认守则');expect((screen.getByRole('button',{name:'保存'}) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(box,{target:{value:'说英文'}});
    fireEvent.click(screen.getByRole('button',{name:/^互动/}));
    expect((screen.getByRole('textbox',{name:'提示词'}) as HTMLTextAreaElement).value).toBe('一步一步');
    fireEvent.click(screen.getByRole('button',{name:/^主提示词/}));
    expect((screen.getByRole('textbox',{name:'主提示词'}) as HTMLTextAreaElement).value).toBe('说英文');
    fireEvent.click(screen.getByRole('button',{name:'保存'}));
    expect((await screen.findByRole('status')).textContent).toContain('已保存');
    expect(posts('/api/teaching/main')).toEqual([{text:'说英文'}]);
    fireEvent.click(screen.getByRole('button',{name:'恢复默认'}));expect(posts('/api/teaching/main')).toHaveLength(1);
    fireEvent.click(screen.getByRole('button',{name:'确认恢复默认？'}));
    await waitFor(()=>expect((screen.getByRole('textbox',{name:'主提示词'}) as HTMLTextAreaElement).value).toBe('默认守则'));
    expect(posts('/api/teaching/main')[1]).toEqual({text:null});
  });
  it('adds a mode, opens it, and deletes it',async()=>{
    render(<SettingsView/>);
    fireEvent.click(await screen.findByRole('button',{name:'新增模式'}));
    fireEvent.change(screen.getByRole('textbox',{name:'名称'}),{target:{value:'苏格拉底'}});
    fireEvent.change(screen.getByRole('textbox',{name:'提示词'}),{target:{value:'只提问'}});
    fireEvent.click(screen.getByRole('button',{name:'保存'}));
    const added=await screen.findByRole('button',{name:'苏格拉底'});
    await waitFor(()=>expect(added.getAttribute('aria-current')).toBe('true'));
    expect(posts('/api/teaching/mode')).toEqual([{name:'苏格拉底',hint:'',prompt:'只提问'}]);
    fireEvent.click(screen.getByRole('button',{name:'删除'}));fireEvent.click(screen.getByRole('button',{name:'确认删除？'}));
    await waitFor(()=>expect(screen.queryByRole('button',{name:'苏格拉底'})).toBeNull());
    expect(posts('/api/teaching/remove')).toEqual([{id:'m-1'}]);
  });
  it('asks an unpaired device to pair',async()=>{
    fetchMock=vi.fn(()=>json({error:'这台设备还没配对。',pair:true},401));vi.stubGlobal('fetch',fetchMock);
    render(<SettingsView/>);
    expect((await screen.findByRole('alert')).textContent).toContain('还没配对');expect(screen.getByRole('button',{name:'去配对'})).toBeTruthy();
  });
});
