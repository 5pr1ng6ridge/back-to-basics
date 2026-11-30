// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../src/App';
import { CaptureBox, RecentFragments } from '../src/components/HomeView';
import { Markdown } from '../src/components/Markdown';
import { nodeHref, parseNodeLink, urlTransform } from '../src/lib/markdown';
import { nodeFromHash } from '../src/lib/nodes';
import type { Courses, Fragments, NodeDetail } from '../src/lib/types';

const json=(value:unknown,status=200)=>Promise.resolve(new Response(JSON.stringify(value),{status}));
const courses:Courses={last:null,due:0,questions_open:0,courses:[]};
const fragments:Fragments={pending:1,fragments:[
  {id:'f-20261125-2',title:'先穿袜子再穿鞋',status:'seed',domain:null,captured:'2026-11-25T12:01:00+08:00',preview:'袜子和鞋：先穿的后脱'},
  {id:'f-20261125-1',title:'撤销操作',status:'sprout',domain:'理学/数学',captured:'2026-11-25T12:00:00+08:00',preview:'撤销要倒着来'},
]};
const fragmentNode:NodeDetail={id:'f-20261125-1',kind:'fragment',title:'撤销操作',aliases:[],path:'05-碎片/撤销操作.md',status:'placed',domain:'理学/数学',captured:'2026-11-25T12:00:00+08:00',
  fragment:{raw:'袜子和鞋：先穿的后脱。见 https://example.com/a',draft:'逆矩阵像撤销键：$A^{-1}A=I$。',question:'哪些操作撤不回？'},md:'',
  links_out:[{id:'inverse-matrix',title:'逆矩阵',kind:'concept',why:'都在讲把一步操作撤回'},{id:'matrix-mult',title:'矩阵乘法',kind:'concept',why:'$AB$ 先做 $B$'}],links_in:[]};
const noteNode:NodeDetail={id:'inverse-matrix',kind:'concept',title:'逆矩阵',aliases:[],path:'10-概念与定理/逆矩阵.md',status:null,domain:null,captured:null,fragment:null,
  md:'## 一句话直觉\n\n能撤回 $A$ 的矩阵，见 [乘法](node:matrix-mult)。\n',
  links_out:[{id:'matrix-mult',title:'矩阵乘法',kind:'concept'},{title:'奇异与非奇异',missing:true}],
  links_in:[{id:'f-20261125-1',title:'撤销操作',kind:'fragment',why:'都在讲把一步操作撤回'}]};

function stub(routes:Record<string,()=>Promise<Response>>) {
  const fetch=vi.fn((url:string)=>{const route=routes[url];return route?route():json({error:'未知'},404);});
  vi.stubGlobal('fetch',fetch);return fetch;
}
beforeEach(()=>{window.scrollTo=vi.fn() as unknown as typeof window.scrollTo;});
afterEach(()=>{cleanup();vi.unstubAllGlobals();localStorage.clear();window.history.replaceState(null,'','/');});

describe('node links',()=>{
  it('parses node: links, keeps them through the URL filter and builds desk hashes',()=>{
    expect(parseNodeLink('node:inverse-matrix')).toBe('inverse-matrix');
    expect(parseNodeLink('node:%E9%80%86')).toBe('逆');
    for(const bad of ['node:','node:a/b','node:%ZZ','https://x'])expect(parseNodeLink(bad)).toBeNull();
    expect(urlTransform('node:inverse-matrix')).toBe('node:inverse-matrix');
    expect(nodeHref('f 1')).toBe('/#/node/f%201');
    expect(nodeFromHash('#/node/f%201')).toBe('f 1');expect(nodeFromHash('#/lesson/u1')).toBeNull();expect(nodeFromHash('#/node/%ZZ')).toBeNull();
  });
  it('renders node: links in Markdown as desk links',()=>{
    render(<Markdown text={'见 [乘法](node:matrix-mult)'}/>);
    expect(screen.getByRole('link',{name:'乘法'}).getAttribute('href')).toBe('/#/node/matrix-mult');
  });
});

describe('capture on the home page',()=>{
  it('saves text, clears the box and offers the new fragment and literal hints',async()=>{
    const fetch=stub({'/api/capture':()=>json({id:'f-20261125-3',status:'seed',hints:[{id:'inverse-matrix',title:'逆矩阵'}]})});
    const saved=vi.fn();render(<CaptureBox onSaved={saved}/>);
    const box=screen.getByRole('textbox',{name:'随手贴'});
    expect((screen.getByRole('button',{name:'存下'}) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(box,{target:{value:'逆矩阵就像撤销'}});
    expect(localStorage.getItem('study-capture-draft')).toBe('逆矩阵就像撤销');
    fireEvent.keyDown(box,{key:'Enter',ctrlKey:true});
    await screen.findByRole('status');
    expect(fetch).toHaveBeenCalledWith('/api/capture',expect.objectContaining({method:'POST',body:JSON.stringify({text:'逆矩阵就像撤销'})}));
    expect((box as HTMLTextAreaElement).value).toBe('');expect(localStorage.getItem('study-capture-draft')).toBeNull();expect(saved).toHaveBeenCalledOnce();
    expect(screen.getByRole('link',{name:'逆矩阵'}).getAttribute('href')).toBe('/#/node/inverse-matrix');
    expect(screen.getByRole('link',{name:'打开这条'}).getAttribute('href')).toBe('/#/node/f-20261125-3');
  });
  it('keeps the text and shows the server error when saving fails',async()=>{
    stub({'/api/capture':()=>json({error:'文本超过 20000 字符'},400)});
    localStorage.setItem('study-capture-draft','上次没存的');
    render(<CaptureBox onSaved={()=>{}}/>);
    const box=screen.getByRole('textbox',{name:'随手贴'}) as HTMLTextAreaElement;expect(box.value).toBe('上次没存的');
    fireEvent.click(screen.getByRole('button',{name:'存下'}));
    expect((await screen.findByRole('alert')).textContent).toContain('20000');expect(box.value).toBe('上次没存的');
  });
  it('lists recent fragments with status, domain and pending count',()=>{
    render(<RecentFragments data={fragments} error=""/>);
    expect(screen.getByRole('button',{name:'归位 1 条'})).toBeTruthy();
    expect(screen.getByRole('link',{name:'撤销操作'}).getAttribute('href')).toBe('/#/node/f-20261125-1');
    expect(screen.getByText('发芽')).toBeTruthy();expect(screen.getByText('待归位')).toBeTruthy();expect(screen.getByText('发芽').getAttribute('title')).toBe('理学/数学');
  });
  it('home keeps working when the fragment API is missing',async()=>{
    stub({'/api/courses':()=>json(courses),'/api/fragments?limit=8':()=>json(courses)});
    render(<App/>);
    expect(await screen.findByText(/碎片暂时读取失败/)).toBeTruthy();expect(screen.getByRole('textbox',{name:'随手贴'})).toBeTruthy();
  });
});

describe('node page',()=>{
  it('shows a fragment with draft, question and both link directions, then follows a link',async()=>{
    window.history.replaceState(null,'','/#/node/f-20261125-1');
    const fetch=stub({'/api/node/f-20261125-1':()=>json(fragmentNode),'/api/node/inverse-matrix':()=>json(noteNode)});
    render(<App/>);
    await screen.findByRole('heading',{level:1,name:'撤销操作'});
    expect(screen.getByText('已归位')).toBeTruthy();expect(screen.getByText('理学/数学')).toBeTruthy();
    expect(screen.getByText(/袜子和鞋：先穿的后脱。/)).toBeTruthy();
    expect(screen.getByRole('link',{name:'https://example.com/a'}).getAttribute('rel')).toContain('noopener');
    expect(document.querySelector('.katex')).toBeTruthy();expect(screen.getByText('哪些操作撤不回？')).toBeTruthy();
    expect(screen.getByText('已归位').getAttribute('title')).toContain('Obsidian');expect(screen.getByRole('heading',{name:'理解（草稿）'})).toBeTruthy();
    expect(screen.getByText('都在讲把一步操作撤回')).toBeTruthy();expect(screen.queryByRole('heading',{name:/被谁连到/})).toBeNull();
    const why=screen.getByRole('link',{name:'矩阵乘法'}).parentElement!.querySelector('p')!;expect(why.querySelectorAll('.katex').length).toBe(2);expect(why.textContent).not.toContain('$');
    act(()=>{window.location.hash='/node/inverse-matrix';window.dispatchEvent(new HashChangeEvent('hashchange'));});
    await screen.findByRole('heading',{level:1,name:'逆矩阵'});
    expect(fetch).toHaveBeenCalledWith('/api/node/inverse-matrix',expect.anything());
    expect(screen.getByRole('link',{name:'乘法'}).getAttribute('href')).toBe('/#/node/matrix-mult');
    expect(screen.getByText('奇异与非奇异（未建）')).toBeTruthy();
    expect(screen.getByRole('link',{name:'撤销操作'}).getAttribute('href')).toBe('/#/node/f-20261125-1');
  });
  it('reloads when the window regains focus, so Obsidian edits show up',async()=>{
    window.history.replaceState(null,'','/#/node/f-20261125-1');
    let current:NodeDetail=fragmentNode;
    stub({'/api/node/f-20261125-1':()=>json(current)});
    render(<App/>);await screen.findByText('已归位');
    current={...fragmentNode,status:'sprout',fragment:{...fragmentNode.fragment!,draft:'我自己的话'}};
    act(()=>{window.dispatchEvent(new Event('focus'));});
    await waitFor(()=>expect(screen.getByText('发芽')).toBeTruthy());expect(screen.getByText('我自己的话')).toBeTruthy();
    expect(screen.getByText('发芽').getAttribute('title')).toContain('AI 不会再覆盖');expect(screen.getByRole('heading',{name:'理解'})).toBeTruthy();
  });
  it('explains a missing node',async()=>{
    window.history.replaceState(null,'','/#/node/gone');
    stub({});render(<App/>);
    expect((await screen.findByRole('alert')).textContent).toContain('找不到这个节点');
  });
});
