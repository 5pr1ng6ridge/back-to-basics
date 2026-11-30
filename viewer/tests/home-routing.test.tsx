// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import App from '../src/App';
import { HomeView, legacyDestination } from '../src/components/HomeView';
import type { Courses } from '../src/lib/types';
const data:Courses={last:'linear',due:4,questions_open:3,courses:[{id:'linear',title:'线性代数',kind:'course',units_total:12,units_done:3,bookmark:{unit:'u1',anchor:'矩阵'},next_ready:{id:'u2',title:'消元'},pending:2,recent:[]},{id:'analysis',title:'数学分析',kind:'course',units_total:8,units_done:0,bookmark:null,next_ready:{id:'limits',title:'极限'},pending:0,recent:[]},{id:'explore',title:'自由探索',kind:'explore',units_total:1,units_done:0,bookmark:null,next_ready:null,pending:0,recent:[{id:'topic',title:'为什么有复数？'}]}]};
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
describe('vault home and routing',()=>{
  it('renders multiple courses with progress, continue links, exploration and review counts',async()=>{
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
    expect(screen.getByRole('link',{name:'为什么有复数？'}).getAttribute('href')).toBe('/c/explore/#/lesson/topic');
    expect(screen.getByRole('button',{name:'复习 4 项'})).toBeTruthy();expect(screen.getByRole('button',{name:'提一个问题'})).toBeTruthy();
  });
  it.each(['#/lesson/unit%201','#/outline'])('redirects legacy root hash %s to the last course',async(hash)=>{
    window.history.replaceState(null,'',`/${hash}`);vi.stubGlobal('fetch',vi.fn(()=>Promise.resolve(new Response(JSON.stringify(data)))));
    const replace=vi.fn();render(<HomeView replace={replace}/>);await waitFor(()=>expect(replace).toHaveBeenCalledWith(`/c/linear/${hash}`));
  });
  it('does not redirect empty hashes or a vault without a last course',()=>{
    expect(legacyDestination(data,'')).toBeNull();expect(legacyDestination({...data,last:null},'#/outline')).toBeNull();expect(legacyDestination(data,'#/unknown')).toBeNull();
  });
});
