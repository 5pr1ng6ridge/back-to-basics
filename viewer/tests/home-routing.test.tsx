// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import App from '../src/App';
import { HomeView, legacyDestination } from '../src/components/HomeView';
import type { Courses } from '../src/lib/types';
const data:Courses={last:'linear',due:4,courses:[{id:'linear',title:'线性代数',kind:'course',units_total:12,units_done:3,bookmark:{unit:'u1',anchor:'矩阵'},next_ready:{id:'u2',title:'消元'},pending:2},{id:'analysis',title:'数学分析',kind:'course',units_total:8,units_done:0,bookmark:null,next_ready:{id:'limits',title:'极限'},pending:0},
  {id:'old-track',title:'复数从哪来',kind:'track',units_total:3,units_done:3,bookmark:{unit:'s3',at:'2026-11-29T10:00:00Z'},next_ready:null,pending:0,goal:'能说清复数为什么必要',status:'done',origin:null},
  {id:'info',title:'信息与压缩',kind:'track',units_total:4,units_done:1,bookmark:{unit:'s2',at:'2026-11-30T10:00:00Z'},next_ready:{id:'s2',title:'熵'},pending:0,goal:'能解释熵为什么是无损压缩的下界',status:'active',origin:{type:'fragment',id:'f-1',title:'随机噪声为什么不可压缩'}}]};
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
describe('vault home and routing',()=>{
  it('renders courses, tracks, continue links and review counts',async()=>{
    window.history.replaceState(null,'','/');vi.stubGlobal('fetch',vi.fn(()=>Promise.resolve(new Response(JSON.stringify(data)))));
    render(<App/>);await screen.findByRole('heading',{name:'线性代数'});
    expect(fetch).toHaveBeenCalledWith('/api/courses',expect.anything());
    // The last course leads the page as one card straight back to where it stopped.
    const resume=screen.getByRole('link',{name:/^继续学习/});
    expect(resume.getAttribute('href')).toBe('/c/linear/#/lesson/u1');expect(resume.textContent).toContain('矩阵');
    expect(screen.getAllByRole('img',{name:'已完成 3 / 12 个单元'}).length).toBe(2);
    expect(screen.getByRole('link',{name:'线性代数'}).getAttribute('href')).toBe('/c/linear/#/lesson/u1');
    expect(screen.getByRole('link',{name:'数学分析'}).getAttribute('href')).toBe('/c/analysis/#/lesson/limits');
    expect(screen.getByText('2 份作答待看')).toBeTruthy();
    expect(screen.getByRole('button',{name:'复习 4 项'})).toBeTruthy();expect(screen.getByRole('button',{name:'开一条支线'})).toBeTruthy();
    // Tracks are listed apart from courses, active first, with goal, origin and progress in stations.
    const titles=[...document.querySelectorAll('.track-card h3')].map(h=>h.textContent);expect(titles).toEqual(['信息与压缩','复数从哪来']);
    expect(screen.getByRole('link',{name:'信息与压缩'}).getAttribute('href')).toBe('/c/info/#/lesson/s2');
    expect(screen.getByText('能解释熵为什么是无损压缩的下界')).toBeTruthy();
    expect(screen.getByRole('link',{name:'从碎片「随机噪声为什么不可压缩」'}).getAttribute('href')).toBe('/#/node/f-1');
    expect(screen.getByRole('img',{name:'已完成 1 / 4 站'})).toBeTruthy();expect(screen.getByText('已走完')).toBeTruthy();
    expect(document.querySelectorAll('.home-course:not(.track-card)').length).toBe(2);
  });
  it.each(['#/lesson/unit%201','#/outline'])('redirects legacy root hash %s to the last course',async(hash)=>{
    window.history.replaceState(null,'',`/${hash}`);vi.stubGlobal('fetch',vi.fn(()=>Promise.resolve(new Response(JSON.stringify(data)))));
    const replace=vi.fn();render(<HomeView replace={replace}/>);await waitFor(()=>expect(replace).toHaveBeenCalledWith(`/c/linear/${hash}`));
  });
  it('does not redirect empty hashes or a vault without a last course',()=>{
    expect(legacyDestination(data,'')).toBeNull();expect(legacyDestination({...data,last:null},'#/outline')).toBeNull();expect(legacyDestination(data,'#/unknown')).toBeNull();
  });
});

it('keeps one labeled graph link and an icon-only home link on the desk',async()=>{
  window.history.replaceState(null,'','/');
  vi.stubGlobal('fetch',vi.fn(()=>Promise.resolve(new Response(JSON.stringify(data)))));
  render(<HomeView/>);
  await screen.findByRole('heading',{name:'线性代数'});
  const home=screen.getByRole('link',{name:'主页'});
  expect(home.getAttribute('href')).toBe('/');
  expect(home.querySelector('svg')).toBeTruthy();
  expect(home.textContent).toBe('');
  expect(screen.getByRole('link',{name:'知识图谱'}).getAttribute('href')).toBe('#/graph');
  expect(screen.getByRole('link',{name:'设置'}).getAttribute('href')).toBe('#/settings');
});
