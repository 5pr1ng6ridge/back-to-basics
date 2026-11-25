// Uses installed Microsoft Edge; run against an isolated COPY of a vault in the OS temp directory.
// npm run test:browser -- --vault <temporary-vault> --url http://127.0.0.1:4790 --output <screenshots>
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright-core';

const args=Object.fromEntries(process.argv.slice(2).reduce((pairs,arg,i,all)=>arg.startsWith('--')?[...pairs,[arg.slice(2),all[i+1]]]:pairs,[]));
assert(args.vault,'Pass --vault pointing to a temporary copy, never the learner vault');
const vault=path.resolve(args.vault),temp=path.resolve(os.tmpdir());
const relative=path.relative(temp,vault);
assert(relative&&!relative.startsWith('..')&&!path.isAbsolute(relative),'Browser smoke writes fixtures only inside the OS temp directory');
const origin=args.url??'http://127.0.0.1:4790';
const health=await (await fetch(`${origin}/health`)).json();
assert.equal(path.resolve(health.root),vault,'The server must serve exactly this temporary copy');
const output=path.resolve(args.output??path.join(path.dirname(vault),'screenshots'));
await mkdir(output,{recursive:true});
const server=fileURLToPath(new URL('../../server/',import.meta.url));
const attemptPath=path.join(vault,'.study/strang-ila/attempts.jsonl');
const lines=async()=>(await readFile(attemptPath,'utf8')).split(/\r?\n/).filter(Boolean).length;
function record(unit,item,kind,answer,detail='浏览器验证审阅',verdict='correct') {
  const source='import sys,json; from study_harness import context,attempts; c=context.open_root(sys.argv[1]).course("strang-ila"); attempts.record(c, unit=sys.argv[2],item=sys.argv[3],kind=sys.argv[4],answer=json.loads(sys.argv[5]),detail=sys.argv[6],verdict=sys.argv[7],checker="agent",via="chat")';
  execFileSync('uv',['run','--directory',server,'python','-c',source,vault,unit,item,kind,JSON.stringify(answer),detail,verdict],{timeout:30000,stdio:'pipe'});
}
const browser=await chromium.launch({channel:'msedge',headless:true});
const context=await browser.newContext({viewport:{width:1400,height:900},reducedMotion:'reduce'});
const page=await context.newPage();
page.setDefaultTimeout(15000);
const errors=[],posts=[],images=[];
page.on('pageerror',error=>errors.push(error.message));
page.on('request',request=>{if(request.method()==='POST'&&request.url().endsWith('/api/attempt'))posts.push(request.url());if(/\/api\/page\//.test(request.url()))images.push(request.url());});
let restoreLesson;
const screenshot=async(name)=>{const file=path.join(output,name+'.png');await page.screenshot({path:file});console.log('screenshot:',file);};
async function restored(){await page.locator('.submission-meta').first().waitFor();await page.waitForFunction(()=>document.querySelector('article')?.getAttribute('aria-busy')==='false');}
async function followOff(){const toggle=page.getByRole('button',{name:'跟随',exact:true});if(await toggle.getAttribute('aria-pressed')==='true')await toggle.click();}
async function settleImages(){await page.waitForFunction(()=>[...document.querySelectorAll('.source-page img')].length>0&&[...document.querySelectorAll('.source-page img')].every(image=>image.complete&&image.naturalWidth>0));}
async function jump(value,pdf){await page.getByRole('textbox',{name:'跳转页码'}).fill(value);await page.getByRole('button',{name:'前往',exact:true}).click();await page.locator(`.cite-highlight [data-pdf="${pdf}"]`).waitFor();await settleImages();await page.waitForFunction(pdf=>{const root=document.querySelector('.page-image-scroll'),target=document.querySelector(`[data-pdf="${pdf}"]`);return root&&target&&Math.abs(target.getBoundingClientRect().top-root.getBoundingClientRect().top-16)<3;},pdf);}
try {
  const before=await lines();
  await page.goto(origin+'/');
  await page.getByRole('heading',{name:'线性代数导论（Strang）'}).waitFor();
  const continueLink=page.getByRole('link',{name:'继续学习'});
  assert.equal(await continueLink.getAttribute('href'),'/c/strang-ila/#/lesson/u1.2');
  await screenshot('home-desktop');await continueLink.click();await restored();
  assert.equal(await page.locator('.answer-input input').first().inputValue(),'5, 5');
  assert((await page.locator('.submission-meta').allTextContents()).some(text=>text.includes('已提交 2 次')));
  assert((await page.locator('.submission-meta').allTextContents()).some(text=>text.includes('导师审阅')));
  await page.reload();await restored();assert.equal(await lines(),before,'Reloading u1.2 must not record new attempts');
  await page.goto(origin+'/#/lesson/u1.2');await page.waitForURL('**/c/strang-ila/#/lesson/u1.2');await restored();
  await followOff();
  const cite=page.locator('.page-chip').first();await cite.scrollIntoViewIfNeeded();await cite.click();
  await page.locator('.source-shell.docked').waitFor();
  const metadata=await (await fetch(origin+'/api/materials/strang-ila')).json();const citedPdf=metadata.printed.indexOf('12')+1;
  await page.locator(`.cite-highlight [data-pdf="${citedPdf}"]`).waitFor();await settleImages();
  await page.waitForFunction(pdf=>{const root=document.querySelector('.page-image-scroll'),target=document.querySelector(`[data-pdf="${pdf}"]`);return Math.abs(target.getBoundingClientRect().top-root.getBoundingClientRect().top-16)<3;},citedPdf);
  const layout=await page.evaluate(()=>({content:document.querySelector('.course-content').getBoundingClientRect().right,pane:document.querySelector('.page-panel').getBoundingClientRect().left,margin:getComputedStyle(document.querySelector('.course-content')).marginRight,pages:document.querySelectorAll('.source-page').length}));
  assert(layout.content<=layout.pane+1);assert(layout.pages<12);assert.equal(layout.margin,'480px');
  console.log('real cite click and reflow anchor:',citedPdf,layout);
  await screenshot('source-desktop');
  const requests=images.length;const root=page.locator('.page-image-scroll');await root.hover();await page.mouse.wheel(0,1700);await page.waitForFunction(pdf=>Number(document.querySelector('.source-page')?.dataset.pdf)>pdf-2,citedPdf);await settleImages();assert(images.length>requests,'Wheel scrolling should lazy-load more images');
  await jump('78',metadata.printed.indexOf('78')+1);await jump('#100',100);
  await page.getByLabel('缩放',{exact:true}).selectOption('1.5');await settleImages();
  assert(await page.locator('.source-page img').first().evaluate(image=>image.clientWidth)>600);
  await page.getByLabel('缩放',{exact:true}).selectOption('1');await settleImages();
  const divider=page.getByRole('separator'),box=await divider.boundingBox();
  await page.mouse.move(box.x+box.width/2,box.y+150);await page.mouse.down();await page.mouse.move(box.x-120,box.y+150,{steps:12});await page.mouse.up();
  const persisted=await page.evaluate(()=>Number(localStorage.getItem('study-source-width')));assert(persisted>580&&persisted<630);
  await page.reload();await restored();await followOff();await page.getByRole('button',{name:'原书',exact:true}).click();
  assert.equal(Number(await page.getByRole('separator').getAttribute('aria-valuenow')),persisted);
  await page.getByRole('textbox',{name:'跳转页码'}).click();await page.keyboard.press('Escape');assert.equal(await page.locator('.source-shell').count(),0);
  await page.locator('.page-chip').first().click();await page.locator('.source-shell').waitFor();await page.keyboard.press('Escape');assert.equal(await page.locator('.source-shell').count(),1,'Escape outside docked pane must keep it open');
  await page.getByRole('button',{name:'关闭教材原页'}).click();
  await page.setViewportSize({width:375,height:812});await page.locator('.page-chip').first().click();await page.getByRole('dialog').waitFor();await settleImages();
  assert.equal(await page.evaluate(()=>document.body.style.overflow),'hidden');
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'No horizontal overflow at 375px');
  await screenshot('source-mobile');await page.keyboard.press('Escape');assert.equal(await page.locator('.source-shell').count(),0);assert.equal(await page.evaluate(()=>document.body.style.overflow),'');
  await page.locator('.page-chip').first().click();await page.getByRole('dialog').waitFor();await page.mouse.click(8,400);assert.equal(await page.locator('.source-shell').count(),0,'The mobile backdrop must be clickable');assert.equal(await page.evaluate(()=>document.body.style.overflow),'');
  await screenshot('lesson-mobile');
  await page.setViewportSize({width:1400,height:900});
  const editor=page.locator('.answer-input textarea').first();await editor.click();await editor.fill('正在编辑，保留这段文字');
  const itemCard=editor.locator('xpath=ancestor::section[contains(@class,"widget-card")]');
  record('u1.2','length-angle-predict','text','审阅时的新答案','浏览器 SSE 验证：需要补充理由','partial');
  await itemCard.getByText('浏览器 SSE 验证：需要补充理由',{exact:true}).waitFor();assert.equal(await editor.inputValue(),'正在编辑，保留这段文字');
  await screenshot('review-sse');
  // The user's current u1.1 has only quizzes. Exercise restore guards with copy-only interactive fixtures.
  const lesson=path.join(vault,'.study/strang-ila/lessons/u1.1.md');const original=await readFile(lesson,'utf8');
  const fixtures=[['lincomb2d',{v:1,id:'browser-combination',title:'浏览器恢复验证：线性组合',vectors:[{name:'v_1',value:[1,0]},{name:'v_2',value:[0,1]}],target:[2,2],submit:true}],['rowreduce',{v:1,id:'browser-elimination',title:'浏览器恢复验证：消元',A:[[1,2],[3,4]],submit:true}]];
  await writeFile(lesson,original+'\n\n'+fixtures.map(([type,data])=>'```widget:'+type+'\n'+JSON.stringify(data)+'\n```').join('\n\n')+'\n');
  record('u1.1','browser-combination','vector',['2','2']);record('u1.1','browser-elimination','elimination',{ops:[{op:'eliminate',i:2,j:1,l:'3'}],result:[['1','2'],['0','-2']]});
  const interactiveBefore=await lines();await page.goto(origin+'/c/strang-ila/#/lesson/u1.1');await restored();
  assert.deepEqual(await page.getByRole('slider').evaluateAll(inputs=>inputs.map(input=>input.value)),['2','2']);await page.getByText('命中 b',{exact:true}).waitFor();await page.getByText('完成',{exact:true}).waitFor();
  await page.reload();await restored();await page.getByText('完成',{exact:true}).waitFor();assert.equal(await lines(),interactiveBefore,'Restored lincomb and elimination must not auto-submit');
  assert.equal(posts.length,0,'Read-only restoration checks must never POST an attempt');assert.deepEqual(errors,[]);
  console.log(JSON.stringify({result:'PASS',initialAttempts:before,afterReviewAndCopyFixtures:await lines(),attemptPosts:posts.length,sourceImageRequests:images.length,persistedWidth:persisted,browserErrors:errors,screenshots:output},null,2));
} finally {if(restoreLesson)await restoreLesson();await context.close();await browser.close();}
