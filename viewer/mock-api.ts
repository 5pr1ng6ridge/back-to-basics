import { readFile, stat } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import type { ServerResponse } from 'node:http';
import type { Plugin } from 'vite';
const fixtures=fileURLToPath(new URL('./fixtures/',import.meta.url));
async function jsonFile(name:string):Promise<unknown>{return JSON.parse(await readFile(path.join(fixtures,name),'utf8'));}
export function mockApi():Plugin {
  return {name:'study-mock-api',configureServer(server){
    const clients=new Set<ServerResponse>();
    const attempts:Record<string,Record<string,{answer:unknown;verdict:string;detail:string|null;at:string;count:number;reviewed:boolean}>>={};
    function event(name:string,value:unknown){for(const client of clients)client.write(`event: ${name}\ndata: ${JSON.stringify(value)}\n\n`);}
    const ping=setInterval(()=>event('ping',{}),15000);ping.unref();
    server.watcher.add(fixtures);
    const change=async(file:string)=>{
      const rel=path.relative(fixtures,file).replaceAll('\\','/');
      if(rel.startsWith('../'))return;
      try {
        if(/^lessons\/[^/]+\.md$/.test(rel))event('lesson',{unit:path.basename(file,'.md'),mtime:(await stat(file)).mtimeMs});
        else if(rel==='course.json'||rel==='outline.json'){
          const course=await jsonFile('course.json') as {bookmark:unknown};event('progress',{bookmark:course.bookmark,units:await jsonFile('outline.json')});
        }
      }catch{/* Fixture may be between atomic writes; the next change will retry. */}
    };
    server.watcher.on('change',change);server.watcher.on('add',change);
    server.httpServer?.once('close',()=>{clearInterval(ping);for(const client of clients)client.end();server.watcher.off('change',change);server.watcher.off('add',change);});
    server.middlewares.use((req,res,next)=>{
      const pathname=new URL(req.url??'/','http://localhost').pathname;
      const courseMatch=/^\/c\/([^/]+)(\/.*)?$/.exec(pathname);
      if(courseMatch&&!['strang-demo','calculus-demo','explore'].includes(courseMatch[1])){res.statusCode=404;res.end('课程不存在');return;}
      if(courseMatch&&!courseMatch[2]){res.writeHead(307,{Location:`${pathname}/`});res.end();return;}
      const courseId=courseMatch?.[1]??'strang-demo';
      const raw=courseMatch?.[2]??pathname;
      if(!raw.startsWith('/api/')&&raw!=='/health'){next();return;}
      const send=(status:number,value:unknown)=>{res.statusCode=status;res.setHeader('Content-Type','application/json; charset=utf-8');res.setHeader('Cache-Control','no-store');res.end(JSON.stringify(value));};
      void (async()=>{
        if(req.method==='GET'&&raw==='/api/events'){
          res.writeHead(200,{'Content-Type':'text/event-stream','Cache-Control':'no-cache','Connection':'keep-alive'});res.write(': connected\n\n');clients.add(res);req.on('close',()=>clients.delete(res));return;
        }
        if(req.method==='GET'&&raw==='/health'){send(200,{app:'study-harness',root:fixtures.replaceAll('\\','/'),version:'0.2.0'});return;}
        if(req.method==='GET'&&raw==='/api/courses'){
          const fixture=await jsonFile('course.json') as {course:{title:string};bookmark:unknown};
          const units=await jsonFile('outline.json') as {id:string;title:string;state:string}[];
          send(200,{last:'strang-demo',due:3,questions_open:2,courses:[{id:'strang-demo',title:fixture.course.title,kind:'course',units_total:units.length,units_done:units.filter(u=>u.state==='done').length,bookmark:fixture.bookmark,next_ready:units.find(u=>u.state==='ready')??null,pending:0,recent:[]},{id:'calculus-demo',title:'微积分 · 从变化率出发',kind:'course',units_total:2,units_done:0,bookmark:null,next_ready:{id:'01-vectors',title:'从向量例子开始'},pending:0,recent:[]},{id:'explore',title:'自由探索',kind:'explore',units_total:1,units_done:0,bookmark:null,next_ready:null,pending:0,recent:[{id:'01-vectors',title:'线性组合能描述哪些运动？'}]}]});return;
        }
        if(req.method==='GET'&&raw==='/api/course'){
          const fixture=await jsonFile('course.json') as {course:Record<string,unknown>};send(200,{...fixture,course:{...fixture.course,id:courseId,...(courseId==='explore'?{title:'自由探索',kind:'explore'}:courseId==='calculus-demo'?{title:'微积分 · 从变化率出发'}:{})},units:await jsonFile('outline.json')});return;
        }
        const material=/^\/api\/materials\/([^/]+)$/.exec(raw);
        if(req.method==='GET'&&material){
          if(!['strang','long-book'].includes(material[1])){send(404,{error:'教材不存在'});return;}
          const page_count=material[1]==='long-book'?1780:12;
          send(200,{sid:material[1],title:material[1]==='strang'?'线性代数导论（示例页）':'长教材示例',short:material[1]==='strang'?'Strang':'长教材',page_count,printed:Array.from({length:page_count},(_,i)=>i===0?null:i===1?'xii':material[1]==='long-book'?`2-${i-1}`:String(i-1)),sizes:Array.from({length:page_count},()=>[600,800])});return;
        }
        const saved=/^\/api\/attempts\/([^/]+)$/.exec(raw);
        if(req.method==='GET'&&saved){send(200,{items:attempts[`${courseId}/${decodeURIComponent(saved[1])}`]??{}});return;}
        const lesson=/^\/api\/lesson\/([^/]+)$/.exec(raw);
        if(req.method==='GET'&&lesson){
          const unit=decodeURIComponent(lesson[1]);
          if(!/^[A-Za-z0-9_-]+$/.test(unit)){send(404,{error:'课文不存在'});return;}
          const file=path.join(fixtures,'lessons',`${unit}.md`);
          try{const md=await readFile(file,'utf8');send(200,{unit,title:md.split('\n')[0].replace(/^#\s*/,''),md,mtime:(await stat(file)).mtimeMs});}catch{send(404,{error:'该单元尚无课文'});}return;
        }
        const resolve=/^\/api\/resolve\/([^/]+)\/([^/]+)$/.exec(raw);
        if(req.method==='GET'&&resolve){
          const sid=decodeURIComponent(resolve[1]),printed=decodeURIComponent(resolve[2]),n=Number(printed);
          if(sid!=='strang'||!Number.isInteger(n)||n<1||n>10){send(404,{error:'示例教材没有这个印刷页码'});return;}
          send(200,{sid,printed,pdf:n+2,section:n<5?'§1.1':'§2.1',label:`Strang p.${printed}`,page_count:12});return;
        }
        const printed=/^\/api\/printed\/([^/]+)\/(\d+)$/.exec(raw);
        if(req.method==='GET'&&printed){const n=Number(printed[2]);if(printed[1]!=='strang'||n<1||n>12){send(404,{error:'页码不存在'});return;}send(200,{sid:'strang',pdf:n,printed:n>2?String(n-2):null});return;}
        const page=/^\/api\/page\/(strang|long-book)\/(\d+)\.png$/.exec(raw);
        if(req.method==='GET'&&page&&+page[2]>=1&&+page[2]<=(page[1]==='long-book'?1780:12)){res.setHeader('Content-Type','image/png');res.end(await readFile(path.join(fixtures,'page.png')));return;}
        if(req.method==='POST'&&raw==='/api/attempt'){
          let body='';for await(const chunk of req){body+=chunk;if(body.length>100000){send(413,{error:'答案过长'});return;}}
          const payload=JSON.parse(body) as {unit?:string;item?:string;kind?:string;answer?:unknown};
          if(!payload.unit||!payload.item||!payload.kind||payload.answer===undefined){send(400,{error:'缺少作答字段'});return;}
          const verdict=payload.kind==='text'||payload.kind==='predict'?'pending':payload.answer==='0'?'incorrect':Array.isArray(payload.answer)&&payload.answer.length===1?'partial':'correct';
          const detail=verdict==='pending'?null:'示例模式：这里只演示反馈，真实课程由服务器评分。';
          const key=`${courseId}/${payload.unit}`;const items=attempts[key]??={};
          items[payload.item]={answer:payload.answer,verdict,detail,at:new Date().toISOString(),count:(items[payload.item]?.count??0)+1,reviewed:false};
          send(200,{verdict,detail});event('attempts',{units:[payload.unit]});return;
        }
        send(404,{error:'没有这个接口'});
      })().catch(error=>send(400,{error:error instanceof Error?error.message:'请求格式错误'}));
    });
  }};
}
