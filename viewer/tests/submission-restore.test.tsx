// @vitest-environment jsdom
import { StrictMode } from 'react';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AttemptsContext } from '../src/lib/attempts';
import type { AttemptEntry } from '../src/lib/types';
import { Widget } from '../src/widgets/Widget';
import { LessonView } from '../src/components/LessonView';
vi.mock('mafs',()=>({Mafs:({children}:any)=><div>{children}</div>,Coordinates:{Cartesian:()=>null},LaTeX:()=>null,Line:{ThroughPoints:()=>null},Point:()=>null,Polygon:()=>null,Vector:()=>null}));
const entry=(answer:unknown,extra:Partial<AttemptEntry>={}):AttemptEntry=>({answer,verdict:'correct',detail:'已核对',at:'2026-10-23T09:00:00Z',count:2,reviewed:false,...extra});
function savedWidget(type:string,data:object,saved?:AttemptEntry,ready=true) {return <StrictMode><AttemptsContext value={{items:saved?{q:saved}:{},ready}}><Widget type={type} source={JSON.stringify({v:1,id:'q',...data})}/></AttemptsContext></StrictMode>;}
beforeEach(()=>{vi.stubGlobal('fetch',vi.fn(()=>Promise.resolve(new Response(JSON.stringify({verdict:'correct',detail:null})))));vi.stubGlobal('scrollTo',vi.fn());vi.stubGlobal('requestAnimationFrame',(cb:FrameRequestCallback)=>setTimeout(()=>cb(0),0));vi.stubGlobal('cancelAnimationFrame',(id:number)=>clearTimeout(id));});
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
describe('submission restoration',()=>{
  it.each([['vector',['1/2','-2'],'1/2, -2'],['matrix',[['1','0'],['0','1']],'1, 0\n0, 1'],['text','我的解释','我的解释']])('restores %s without submitting', (kind,answer,text)=>{
    render(savedWidget('quiz',{kind,prompt:'题目'},entry(answer)));
    expect((screen.getByLabelText('你的答案') as HTMLInputElement).value).toBe(text);
    expect(screen.getByText(/已提交 2 次/)).toBeTruthy();expect(screen.getByText('正确')).toBeTruthy();expect(fetch).not.toHaveBeenCalled();
  });
  it('restores mcq selections and a locked revealed prediction',()=>{
    render(savedWidget('predict',{kind:'mcq',prompt:'预测',choices:[{id:'a',text:'甲'},{id:'b',text:'乙'}],reveal:'预测解释'},entry('b')));
    expect((screen.getByRole('radio',{name:'乙'}) as HTMLInputElement).checked).toBe(true);
    expect(screen.getByRole('radio',{name:'乙'}).matches(':disabled')).toBe(true);
    expect(screen.getByText('预测解释')).toBeTruthy();expect(fetch).not.toHaveBeenCalled();
  });
  it('refreshes a tutor verdict without clobbering an edited answer',()=>{
    const data={kind:'text',prompt:'说明'};const view=render(savedWidget('quiz',data,entry('之前的解答')));
    fireEvent.change(screen.getByLabelText('你的答案'),{target:{value:'正在修改的解答'}});
    view.rerender(savedWidget('quiz',data,entry('之前的解答',{reviewed:true,verdict:'partial',detail:'补充这一步',at:'2026-10-23T10:00:00Z'})));
    expect((screen.getByLabelText('你的答案') as HTMLTextAreaElement).value).toBe('正在修改的解答');expect(screen.getByText('补充这一步')).toBeTruthy();expect(screen.getByText(/导师审阅/)).toBeTruthy();expect(fetch).not.toHaveBeenCalled();
  });
  it('restores target coefficients after async loading and does not auto-submit',async()=>{
    const data={vectors:[{name:'a',value:[1,0]},{name:'b',value:[0,1]}],target:[2,2],submit:true};
    const view=render(savedWidget('lincomb2d',data,undefined,false));
    view.rerender(savedWidget('lincomb2d',data,entry(['2','2'])));
    await waitFor(()=>expect((screen.getByRole('slider',{name:'系数 c_1'}) as HTMLInputElement).value).toBe('2'));
    expect(screen.getByText('命中 b')).toBeTruthy();expect(fetch).not.toHaveBeenCalled();
    fireEvent.change(screen.getByRole('slider',{name:'系数 c_1'}),{target:{value:'1'}});
    fireEvent.change(screen.getByRole('slider',{name:'系数 c_1'}),{target:{value:'2'}});
    await waitFor(()=>expect(fetch).toHaveBeenCalledTimes(1));
  });
  it('does not submit an initial target hit while waiting for saved attempts',()=>{
    render(savedWidget('lincomb2d',{vectors:[{name:'a',value:[1,1]}],target:[1,1],submit:true},undefined,false));
    expect(fetch).not.toHaveBeenCalled();
  });
  it('replays row operations, allows undo, and never auto-submits the restored completion',()=>{
    const data={A:[[1,2],[3,4]],submit:true};
    render(savedWidget('rowreduce',data,entry({ops:[{op:'eliminate',i:2,j:1,l:'3'}],result:[['1','2'],['0','-2']]})));
    expect(screen.getByText('完成')).toBeTruthy();expect(screen.getByRole('table').textContent).toBe('120-2');expect(fetch).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button',{name:'撤销'}));expect(screen.queryByText('完成')).toBeNull();
    fireEvent.change(screen.getByLabelText('行变换因子'),{target:{value:'3'}});fireEvent.click(screen.getByRole('button',{name:'应用'}));
    expect(fetch).toHaveBeenCalledTimes(1);
  });
  it('falls back to the saved matrix if operations cannot be replayed',()=>{
    render(savedWidget('rowreduce',{A:[[1,2],[3,4]],submit:true},entry({ops:[{op:'scale',i:0,l:'2'}],result:[['1','2'],['0','-2']]})));
    expect(screen.getByRole('table').textContent).toBe('120-2');expect(screen.getByText(/行变换记录不可用/)).toBeTruthy();expect(fetch).not.toHaveBeenCalled();
  });
  it('fetches attempts with a lesson and refreshes verdict on attempts revision only',async()=>{
    const md='# 恢复测试\n\n```widget:quiz\n'+JSON.stringify({v:1,id:'q',kind:'text',prompt:'解释'})+'\n```';
    let saved=entry('原答案');
    const fetchMock=vi.fn((url:string)=>Promise.resolve(new Response(JSON.stringify(url.startsWith('api/attempts')?{items:{q:saved}}:{unit:'u1',title:'恢复测试',md,mtime:1}))));vi.stubGlobal('fetch',fetchMock);
    const props={unit:'u1',revision:0,follow:false,bookmark:null};const view=render(<LessonView {...props}/>);
    await waitFor(()=>expect((screen.getByLabelText('你的答案') as HTMLInputElement).value).toBe('原答案'));
    fireEvent.change(screen.getByLabelText('你的答案'),{target:{value:'编辑中'}});saved=entry('原答案',{reviewed:true,detail:'导师反馈'});
    view.rerender(<LessonView {...props} attemptRevision={1}/>);await screen.findByText('导师反馈');
    expect((screen.getByLabelText('你的答案') as HTMLInputElement).value).toBe('编辑中');expect(fetchMock.mock.calls.filter(([url])=>url.startsWith('api/lesson'))).toHaveLength(1);
    await act(async()=>{});
  });
});
