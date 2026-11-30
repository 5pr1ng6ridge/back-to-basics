// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import App from '../src/App';
import { OutlineView } from '../src/components/OutlineView';
import { ASK_EVENT } from '../src/lib/ask';
import { originHref, originLabel, sortTracks } from '../src/lib/tracks';
import type { CourseData, CourseSummary, NodeDetail, Unit } from '../src/lib/types';

const json=(value:unknown,status=200)=>Promise.resolve(new Response(JSON.stringify(value),{status}));
afterEach(()=>{cleanup();vi.unstubAllGlobals();localStorage.clear();window.history.replaceState(null,'','/');});
function asked() {const seen:string[]=[];window.addEventListener(ASK_EVENT,event=>seen.push((event as CustomEvent<string>).detail));return seen;}

describe('track helpers',()=>{
  it('labels and links where a track started',()=>{
    expect(originLabel({type:'fragment',id:'f-1',title:'噪声'})).toBe('碎片「噪声」');
    expect(originLabel({type:'fragment',id:'f-1',title:null})).toBe('一条已删除的碎片');
    expect(originLabel({type:'unit',course:'strang-ila',unit:'u2.5',title:'逆矩阵',course_title:'线性代数'})).toBe('线性代数 · 逆矩阵');
    expect(originHref({type:'unit',course:'strang-ila',unit:'u2.5',title:'逆矩阵',course_title:'线性代数'})).toBe('/c/strang-ila/#/lesson/u2.5');
    expect(originHref({type:'fragment',id:'f-1',title:'噪声'})).toBe('/#/node/f-1');
  });
  it('lists active tracks first, most recently touched first',()=>{
    const t=(id:string,status:'active'|'paused'|'done',at:string):CourseSummary=>({id,title:id,kind:'track',units_total:3,units_done:0,bookmark:{unit:'s1',at},next_ready:null,pending:0,status});
    expect(sortTracks([t('a','done','3'),t('b','active','1'),t('c','paused','9'),t('d','active','2')]).map(x=>x.id)).toEqual(['d','b','c','a']);
  });
});

describe('track outline',()=>{
  const unit=(id:string,title:string,state:Unit['state'],has_lesson:boolean):Unit=>({id,title,chapter:'信息与压缩',state,has_lesson});
  const course:CourseData['course']={id:'info',title:'信息与压缩',kind:'track',materials:[],goal:'能解释熵为什么是无损压缩的下界',status:'active',
    origin:{type:'fragment',id:'f-1',title:'随机噪声为什么不可压缩',quote:'随机噪声为什么是不可压缩的'}};
  it('shows goal, origin and numbered stations, and asks Claude for the next one',()=>{
    const seen=asked();
    render(<OutlineView units={[unit('s1','计数论证','done',true),unit('s2','熵','active',true),unit('s3','香农编码定理','ready',false)]} course={course}/>);
    expect(screen.getByRole('heading',{level:1,name:'信息与压缩'})).toBeTruthy();
    expect(screen.getByText('能解释熵为什么是无损压缩的下界')).toBeTruthy();
    expect(screen.getByRole('link',{name:'碎片「随机噪声为什么不可压缩」'}).getAttribute('href')).toBe('/#/node/f-1');
    expect(screen.getByText('随机噪声为什么是不可压缩的')).toBeTruthy();
    expect(screen.getByRole('link',{name:/^1\s*计数论证/}).getAttribute('href')).toBe('#/lesson/s1');
    const later=screen.getByText('香农编码定理').closest('div')!;
    expect(later.getAttribute('aria-disabled')).toBeNull();expect(later.className).toBe('planned');
    fireEvent.click(screen.getByRole('button',{name:'开始'}));
    fireEvent.click(screen.getByRole('button',{name:'加一站'}));
    expect(seen).toEqual(['开始支线「信息与压缩」第 3 站「香农编码定理」。','给支线「信息与压缩」加一站：']);
    expect(screen.getAllByRole('button',{name:'开始'}).length).toBe(1);
  });
  it('keeps the chapter outline for ordinary courses',()=>{
    render(<OutlineView units={[unit('u1','向量','ready',true),unit('u2','矩阵','ready',false)]}/>);
    expect(screen.getByRole('heading',{level:1,name:'课程目录'})).toBeTruthy();
    expect(screen.getByText('矩阵').parentElement!.getAttribute('aria-disabled')).toBe('true');
  });
});

describe('fragment page',()=>{
  const fragment:NodeDetail={id:'f-1',kind:'fragment',title:'随机噪声为什么不可压缩',aliases:[],path:'灵感碎片/a.md',status:'placed',domain:'理学/数学',captured:'2026-11-30T04:00:00-08:00',
    fragment:{raw:'随机噪声为什么是不可压缩的',draft:'草稿',question:'问题'},md:'',links_out:[],links_in:[],
    from:{course:'strang-ila',unit:'u2.5',course_title:'线性代数',title:'逆矩阵'},
    branches:[{id:'info',title:'信息与压缩',status:'active',units_done:1,units_total:4}]};
  it('shows where it came from, the tracks grown from it, and starts another',async()=>{
    const seen=asked();
    window.history.replaceState(null,'','/#/node/f-1');
    vi.stubGlobal('fetch',vi.fn((url:string)=>url==='/api/node/f-1'?json(fragment):json({error:'未知'},404)));
    render(<App/>);
    await screen.findByRole('heading',{level:1,name:'随机噪声为什么不可压缩'});
    expect(screen.getByRole('link',{name:'来自 线性代数 · 逆矩阵'}).getAttribute('href')).toBe('/c/strang-ila/#/lesson/u2.5');
    expect(screen.getByRole('link',{name:'信息与压缩'}).getAttribute('href')).toBe('/c/info/');
    expect(screen.getByText('1/4 站')).toBeTruthy();
    fireEvent.click(screen.getByRole('button',{name:'再开一条支线'}));
    expect(seen).toEqual(['把碎片「随机噪声为什么不可压缩」（f-1）展开成一条支线。']);
  });
  it('offers to grow a track when there is none yet',async()=>{
    window.history.replaceState(null,'','/#/node/f-1');
    vi.stubGlobal('fetch',vi.fn(()=>json({...fragment,from:null,branches:[]})));
    render(<App/>);
    expect(await screen.findByRole('button',{name:'展开成支线'})).toBeTruthy();
    expect(screen.queryByRole('link',{name:/^来自/})).toBeNull();
  });
});
