// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { PagePanel, readPaneWidth } from '../src/components/PagePanel';
import type { MaterialPages } from '../src/lib/types';
let wide=true;
class Observer {
  static instances:Observer[]=[];
  callback:IntersectionObserverCallback;root:unknown;observe=vi.fn();disconnect=vi.fn();
  constructor(callback:IntersectionObserverCallback,options?:IntersectionObserverInit){this.callback=callback;this.root=options?.root;Observer.instances.push(this);}
  enter(){this.callback([{isIntersecting:true}] as IntersectionObserverEntry[],this as unknown as IntersectionObserver);}
}
const pages:MaterialPages={sid:'book',title:'教材',page_count:1780,printed:Array.from({length:1780},(_,i)=>i===0?null:i===1?'xii':`2-${i-1}`),sizes:Array.from({length:1780},()=>[600,800])};
const props={materials:[{id:'book',title:'教材'}],citation:null,width:480,onWidth:vi.fn(),onClose:vi.fn()};
beforeEach(()=>{wide=true;localStorage.clear();Observer.instances=[];vi.stubGlobal('innerWidth',1400);vi.stubGlobal('matchMedia',()=>({matches:wide,addEventListener:()=>{},removeEventListener:()=>{}}));vi.stubGlobal('IntersectionObserver',Observer);vi.stubGlobal('fetch',vi.fn(()=>Promise.resolve(new Response(JSON.stringify(pages)))));});
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
describe('continuous source pane',()=>{
  it('virtualizes a 1780-page material and lazy-loads only near pages',async()=>{
    const {container}=render(<PagePanel {...props}/>);await screen.findByText('PDF 1');
    expect(container.querySelectorAll('.source-page').length).toBeLessThan(10);
    expect(container.querySelectorAll('.source-page img')).toHaveLength(0);
    expect(Observer.instances.every(o=>o.root===container.querySelector('.page-image-scroll'))).toBe(true);
    act(()=>Observer.instances.forEach(o=>o.enter()));
    expect(container.querySelectorAll('.source-page img').length).toBeGreaterThan(0);
    const scroller=container.querySelector('.page-image-scroll') as HTMLDivElement;
    fireEvent.scroll(scroller,{target:{scrollTop:500000}});
    expect(container.querySelectorAll('.source-page').length).toBeLessThan(10);
    expect(container.querySelector('[data-pdf="1"]')).toBeNull();
  });
  it('jumps using exact printed labels, roman labels and #PDF, and rejects unknown labels',async()=>{
    const {container}=render(<PagePanel {...props}/>);await screen.findByText('PDF 1');
    function jump(value:string){fireEvent.change(screen.getByLabelText('跳转页码'),{target:{value}});fireEvent.click(screen.getByRole('button',{name:'前往'}));}
    jump('2-45');expect(container.querySelector('[data-pdf="47"]')).toBeTruthy();expect(container.querySelector('.cite-highlight [data-pdf="47"]')).toBeTruthy();expect(localStorage.getItem('study-source-page:book')).toBe('47');
    jump('xii');expect(container.querySelector('.cite-highlight [data-pdf="2"]')).toBeTruthy();
    jump('#1780');expect(container.querySelector('.cite-highlight [data-pdf="1780"]')).toBeTruthy();
    jump('45');expect(screen.getByRole('alert').textContent).toContain('找不到这个页码');
  });
  it('scrolls and highlights citation targets even when already open',async()=>{
    const view=render(<PagePanel {...props} citation={{sid:'book',printed:'2-899'}}/>);
    await waitFor(()=>expect(view.container.querySelector('.cite-highlight [data-pdf="901"]')).toBeTruthy());
    view.rerender(<PagePanel {...props} citation={{sid:'book',printed:'xii'}}/>);
    await waitFor(()=>expect(view.container.querySelector('.cite-highlight [data-pdf="2"]')).toBeTruthy());
  });
  it('keeps a cited page anchored when earlier cropped images change height',async()=>{
    const view=render(<PagePanel {...props} citation={{sid:'book',printed:'2-45'}}/>);
    await waitFor(()=>expect(view.container.querySelector('.cite-highlight [data-pdf="47"]')).toBeTruthy());
    act(()=>Observer.instances.forEach(o=>o.enter()));
    const scroller=view.container.querySelector('.page-image-scroll') as HTMLDivElement;
    const before=scroller.scrollTop;
    const image=view.container.querySelector('[data-pdf="46"] img') as HTMLImageElement;
    expect(image).toBeTruthy();
    Object.defineProperties(image,{naturalWidth:{value:600},naturalHeight:{value:700}});
    fireEvent.load(image);
    expect(scroller.scrollTop).toBeLessThan(before);
    expect(view.container.querySelector('.cite-highlight [data-pdf="47"]')).toBeTruthy();
    // Zoom changes all placeholder heights; the same page must remain the anchor.
    fireEvent.change(screen.getByLabelText('缩放'),{target:{value:'1.5'}});
    expect(view.container.querySelector('.cite-highlight [data-pdf="47"]')).toBeTruthy();
    expect(scroller.scrollTop).toBeGreaterThan(before);
  });
  it('closes the narrow drawer from its backdrop but keeps internal clicks open',async()=>{
    wide=false;const close=vi.fn();const view=render(<PagePanel {...props} onClose={close}/>);
    await screen.findByRole('dialog');
    fireEvent.click(screen.getByRole('heading',{name:'教材原书'}));expect(close).not.toHaveBeenCalled();
    fireEvent.click(view.container.querySelector('.source-shell')!);expect(close).toHaveBeenCalledOnce();
  });
  it('remembers the last page per material when reopening without a citation',async()=>{
    localStorage.setItem('study-source-page:book','1123');const view=render(<PagePanel {...props}/>);
    await waitFor(()=>expect(view.container.querySelector('[data-pdf="1123"]')).toBeTruthy());
  });
  it('persists accessible divider width changes and keeps docked body scroll enabled',async()=>{
    render(<PagePanel {...props}/>);await screen.findByText('PDF 1');
    fireEvent.keyDown(screen.getByRole('separator'),{key:'ArrowLeft'});expect(props.onWidth).toHaveBeenLastCalledWith(504);expect(readPaneWidth()).toBe(504);expect(document.body.style.overflow).toBe('');
    fireEvent.keyDown(document,{key:'Escape'});expect(props.onClose).not.toHaveBeenCalled();
    screen.getByRole('button',{name:'关闭教材原页'}).focus();fireEvent.keyDown(document,{key:'Escape'});expect(props.onClose).toHaveBeenCalled();
  });
  it('uses an accessible narrow-screen overlay and restores scroll on close',async()=>{
    wide=false;const close=vi.fn();const view=render(<PagePanel {...props} onClose={close}/>);await screen.findByRole('dialog');
    expect(document.body.style.overflow).toBe('hidden');expect(screen.getByRole('dialog').getAttribute('aria-modal')).toBe('true');expect(screen.queryByRole('separator')).toBeNull();
    fireEvent.keyDown(document,{key:'Escape'});expect(close).toHaveBeenCalledOnce();view.unmount();expect(document.body.style.overflow).toBe('');
  });
});
