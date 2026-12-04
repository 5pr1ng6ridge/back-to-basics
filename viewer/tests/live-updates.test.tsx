// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../src/App';
import { LessonView } from '../src/components/LessonView';
import type { CourseData, Lesson } from '../src/lib/types';

class MockEventSource extends EventTarget {
  static instances:MockEventSource[]=[];
  onopen:(()=>void)|null=null;
  onerror:(()=>void)|null=null;
  close=vi.fn();
  constructor(public url:string){super();MockEventSource.instances.push(this);}
  open(){this.onopen?.();}
  disconnect(){this.onerror?.();}
  emit(name:string,data:unknown){this.dispatchEvent(new MessageEvent(name,{data:JSON.stringify(data)}));}
}
function deferred<T>() {
  let resolve!:(value:T)=>void;
  const promise=new Promise<T>(done=>{resolve=done;});
  return {promise,resolve};
}
function json(value:unknown){return new Response(JSON.stringify(value),{headers:{'Content-Type':'application/json'}});}
function course(bookmarkUnit='u1',title='Course'):CourseData {
  return {course:{id:'course',title,materials:[]},bookmark:{unit:bookmarkUnit,anchor:'Target'},units:['u1','u2'].map(id=>({id,title:id,chapter:'Chapter',state:'ready',has_lesson:true}))};
}
function lesson(unit:string,text:string):Lesson {return {unit,title:unit,md:`# ${text}\n\n## Target\n\nContent`,mtime:1};}
let currentCourse:CourseData;
let lessons:Record<string,Lesson>;
let nextCourse:ReturnType<typeof deferred<Response>>|null;
let nextLesson:ReturnType<typeof deferred<Response>>|null;
let fetchMock:ReturnType<typeof vi.fn<typeof fetch>>;
let scrollTo:ReturnType<typeof vi.fn>;
let scrollIntoView:ReturnType<typeof vi.fn<HTMLElement['scrollIntoView']>>;

beforeEach(()=>{
  MockEventSource.instances=[];
  currentCourse=course();lessons={u1:lesson('u1','First lesson'),u2:lesson('u2','Second lesson')};
  nextCourse=null;nextLesson=null;
  window.history.replaceState(null,'','/c/course/#/lesson/u1');
  scrollTo=vi.fn();scrollIntoView=vi.fn();
  vi.stubGlobal('scrollTo',scrollTo);
  vi.stubGlobal('scrollY',0);
  vi.stubGlobal('matchMedia',vi.fn(()=>({matches:false})));
  vi.spyOn(HTMLElement.prototype,'scrollIntoView').mockImplementation(scrollIntoView);
  vi.stubGlobal('requestAnimationFrame',(callback:FrameRequestCallback)=>setTimeout(()=>callback(0),0));
  vi.stubGlobal('cancelAnimationFrame',(id:number)=>clearTimeout(id));
  vi.stubGlobal('EventSource',MockEventSource);
  fetchMock=vi.fn<typeof fetch>((input)=>{
    const url=String(input);
    if(url.startsWith('api/attempts/'))return Promise.resolve(json({items:{}}));
    if(url==='api/course') {
      if(nextCourse){const pending=nextCourse;nextCourse=null;return pending.promise;}
      return Promise.resolve(json(currentCourse));
    }
    if(url.startsWith('api/lesson/')) {
      if(nextLesson){const pending=nextLesson;nextLesson=null;return pending.promise;}
      return Promise.resolve(json(lessons[decodeURIComponent(url.slice('api/lesson/'.length))]));
    }
    throw new Error(`Unexpected fetch: ${url}`);
  });
  vi.stubGlobal('fetch',fetchMock);
});
afterEach(()=>{cleanup();vi.restoreAllMocks();vi.unstubAllGlobals();});
async function openApp() {
  render(<App/>);
  await screen.findByRole('heading',{name:'First lesson'});
  await waitFor(()=>expect(scrollIntoView).toHaveBeenCalled());
  const events=MockEventSource.instances[0];
  act(()=>events.open());
  await waitFor(()=>expect(requestCount('api/course')).toBe(2));
  await waitFor(()=>expect(screen.getByRole('article').getAttribute('aria-busy')).toBe('false'));
  return events;
}
function requestCount(url:string){return fetchMock.mock.calls.filter(([input])=>String(input)===url).length;}

// jsdom does not implement this browser method.
Object.defineProperty(HTMLElement.prototype,'scrollIntoView',{configurable:true,writable:true,value:()=>{}});

describe('SSE reconnect recovery',()=>{
  it.each(['#/lesson/u2','#/outline'])('preserves explicit initial navigation %s on first connection',async(hash)=>{
    window.history.replaceState(null,'',hash);
    render(<App/>);
    await screen.findByText('Course');
    const events=MockEventSource.instances[0];
    const pending=deferred<Response>();nextCourse=pending;
    act(()=>events.open());
    await act(async()=>pending.resolve(json(currentCourse)));
    expect(requestCount('api/course')).toBe(2);
    expect(window.location.hash).toBe(hash);
    if(hash==='#/lesson/u2')expect(screen.getByRole('heading',{name:'Second lesson'})).toBeTruthy();
    else expect(screen.getByRole('heading',{name:'课程目录'})).toBeTruthy();
  });

  it('refreshes course and the visible lesson without navigating when follow is off',async()=>{
    const events=await openApp();
    fireEvent.click(screen.getByRole('button',{name:'跟随'}));
    await waitFor(()=>expect(screen.getByRole('article').getAttribute('aria-busy')).toBe('false'));
    act(()=>events.disconnect());
    expect(screen.getByLabelText('连接中，将自动重连')).toBeTruthy();
    currentCourse=course('u2','Updated course');lessons.u1=lesson('u1','Edited while disconnected');
    vi.stubGlobal('scrollY',480);scrollTo.mockClear();scrollIntoView.mockClear();
    act(()=>events.open());
    await screen.findByText('Updated course');
    await screen.findByRole('heading',{name:'Edited while disconnected'});
    await waitFor(()=>expect(scrollTo).toHaveBeenCalledWith(0,480));
    expect(window.location.hash).toBe('#/lesson/u1');
    expect(screen.getByRole('button',{name:'跟随'}).getAttribute('aria-pressed')).toBe('false');
    expect(scrollIntoView).not.toHaveBeenCalled();
    expect(requestCount('api/course')).toBe(3);
    expect(screen.getByLabelText('实时连接已建立')).toBeTruthy();
    fireEvent.click(screen.getByRole('button',{name:'跟随'}));
    await screen.findByRole('heading',{name:'Second lesson'});
    expect(window.location.hash).toBe('#/lesson/u2');
    cleanup();expect(events.close).toHaveBeenCalledOnce();
  });

  it('follows the latest bookmark on reconnect and refreshes the previously visible lesson',async()=>{
    const events=await openApp();
    currentCourse=course('u2');
    act(()=>events.disconnect());
    act(()=>events.open());
    await screen.findByRole('heading',{name:'Second lesson'});
    expect(window.location.hash).toBe('#/lesson/u2');
    expect(requestCount('api/lesson/u1')).toBe(3);
    expect(requestCount('api/lesson/u2')).toBe(1);
    await waitFor(()=>expect(scrollIntoView).toHaveBeenLastCalledWith({behavior:'smooth',block:'start'}));
  });

  it('scrolls once when the bookmark moves, and stays put while later sections are saved',async()=>{
    const events=await openApp();
    scrollIntoView.mockClear();
    lessons.u1={...lessons.u1,md:lessons.u1.md+'\n\n## Later\n\nMore'};
    act(()=>events.emit('lesson',{unit:'u1'}));
    await screen.findByRole('heading',{name:'Later'});
    await act(async()=>{await new Promise(resolve=>setTimeout(resolve,20));});
    expect(scrollIntoView).not.toHaveBeenCalled();
    act(()=>events.emit('progress',{bookmark:{unit:'u1',anchor:'Later'},units:currentCourse.units}));
    await waitFor(()=>expect(scrollIntoView).toHaveBeenCalledOnce());
  });

  it('uses the latest follow preference when a reconnect snapshot is delayed',async()=>{
    const events=await openApp();
    const pending=deferred<Response>();nextCourse=pending;
    act(()=>events.open());
    fireEvent.click(screen.getByRole('button',{name:'跟随'}));
    await act(async()=>pending.resolve(json(course('u2','Latest snapshot'))));
    await screen.findByText('Latest snapshot');
    expect(window.location.hash).toBe('#/lesson/u1');
    fireEvent.click(screen.getByRole('button',{name:'跟随'}));
    await screen.findByRole('heading',{name:'Second lesson'});
    expect(window.location.hash).toBe('#/lesson/u2');
  });

  it('does not let a delayed reconnect snapshot overwrite newer progress events',async()=>{
    const events=await openApp();
    const pending=deferred<Response>();nextCourse=pending;
    act(()=>events.open());
    const latest=course('u2');latest.units[1].title='Newest unit title';
    act(()=>events.emit('progress',{bookmark:latest.bookmark,units:latest.units}));
    await screen.findByRole('heading',{name:'Second lesson'});
    await act(async()=>pending.resolve(json(course('u1','New course metadata'))));
    await screen.findByText('New course metadata');
    expect(window.location.hash).toBe('#/lesson/u2');
    expect(screen.getByRole('option',{name:'Newest unit title'})).toBeTruthy();
  });

  it('ignores superseded reconnect responses even when fetch resolves after abort',async()=>{
    const events=await openApp();
    const stale=deferred<Response>();nextCourse=stale;
    act(()=>events.open());
    const staleSignal=fetchMock.mock.calls.filter(([url])=>url==='api/course').at(-1)?.[1]?.signal;
    currentCourse=course('u2','Newest connection');
    act(()=>events.disconnect());act(()=>events.open());
    await screen.findByText('Newest connection');
    await screen.findByRole('heading',{name:'Second lesson'});
    expect(staleSignal?.aborted).toBe(true);
    await act(async()=>stale.resolve(json(course('u1','Stale connection'))));
    expect(screen.queryByText('Stale connection')).toBeNull();
    expect(window.location.hash).toBe('#/lesson/u2');
  });
});

describe('attempts SSE',()=>{
  it('refreshes the visible unit only when it appears in the attempts event',async()=>{
    const events=await openApp();const before=requestCount('api/attempts/u1');
    act(()=>events.emit('attempts',{units:['u2']}));
    expect(requestCount('api/attempts/u1')).toBe(before);
    act(()=>events.emit('attempts',{units:['u1']}));
    await waitFor(()=>expect(requestCount('api/attempts/u1')).toBe(before+1));
  });
});

describe('LessonView delayed response preference',()=>{
  it('discards pending scroll restoration when follow is enabled before the frame runs',async()=>{
    const frames=new Map<number,FrameRequestCallback>();let frameId=0;
    vi.stubGlobal('requestAnimationFrame',(callback:FrameRequestCallback)=>{frames.set(++frameId,callback);return frameId;});
    vi.stubGlobal('cancelAnimationFrame',(id:number)=>frames.delete(id));
    function flushFrames(){act(()=>{const pending=[...frames.values()];frames.clear();pending.forEach(callback=>callback(0));});}
    const props={unit:'u1',revision:0,follow:false,bookmark:{unit:'u1',anchor:'Target'}};
    const view=render(<LessonView {...props}/>);
    await screen.findByRole('heading',{name:'First lesson'});
    flushFrames();scrollTo.mockClear();scrollIntoView.mockClear();

    const pending=deferred<Response>();nextLesson=pending;
    view.rerender(<LessonView {...props} revision={1}/>);
    vi.stubGlobal('scrollY',500);
    await act(async()=>pending.resolve(json(lesson('u1','Refreshed lesson'))));
    expect(frames.size).toBe(1);
    view.rerender(<LessonView {...props} revision={1} follow/>);
    expect(frames.size).toBe(1);
    flushFrames();
    expect(scrollIntoView).toHaveBeenCalledOnce();
    expect(scrollTo).not.toHaveBeenCalled();

    vi.stubGlobal('scrollY',800);
    view.rerender(<LessonView {...props} revision={1}/>);
    flushFrames();
    expect(scrollTo).not.toHaveBeenCalled();
    expect(window.scrollY).toBe(800);
  });

  it.each([true,false])('uses current follow preference after a request starts with follow=%s',async(initialFollow)=>{
    const props={unit:'u1',revision:0,follow:initialFollow,bookmark:{unit:'u1',anchor:'Target'}};
    const view=render(<LessonView {...props}/>);
    await screen.findByRole('heading',{name:'First lesson'});
    await waitFor(()=>expect(screen.getByRole('article').getAttribute('aria-busy')).toBe('false'));
    const pending=deferred<Response>();nextLesson=pending;
    view.rerender(<LessonView {...props} revision={1}/>);
    view.rerender(<LessonView {...props} revision={1} follow={!initialFollow}/>);
    // Let the preference change's layout effect finish before checking the response.
    await act(async()=>{await new Promise(resolve=>setTimeout(resolve,10));});
    // Turning follow on goes to the bookmark right away; the late response must not move the page again.
    if(!initialFollow)expect(scrollIntoView).toHaveBeenCalledWith({behavior:'smooth',block:'start'});
    scrollTo.mockClear();scrollIntoView.mockClear();vi.stubGlobal('scrollY',640);
    await act(async()=>pending.resolve(json(lesson('u1','Updated lesson'))));
    await screen.findByRole('heading',{name:'Updated lesson'});
    if(initialFollow)await waitFor(()=>expect(scrollTo).toHaveBeenCalledWith(0,640));
    else {await act(async()=>{await new Promise(resolve=>setTimeout(resolve,20));});expect(scrollTo).not.toHaveBeenCalled();}
    expect(scrollIntoView).not.toHaveBeenCalled();
    expect(requestCount('api/lesson/u1')).toBe(2);
  });
});
