import { describe,it,expect } from 'vitest';
import { parseWidget } from '../src/lib/widgets';
import type { WidgetType } from '../src/lib/types';
const valid:Record<WidgetType,object>={
  lincomb2d:{v:1,id:'v1',vectors:[{name:'v',value:[2,1]}]},
  rowreduce:{v:1,id:'r1',A:[[1,'1/2'],[0,2]],b:[1,2],allow:['eliminate','scale']},
  predict:{v:1,id:'p1',prompt:'$2x=3$',kind:'numeric',reveal:'$x=3/2$'},
  quiz:{v:1,id:'q1',prompt:'选择',kind:'mcq',choices:[{id:'a',text:'A'},{id:'b',text:'B'}]},
  figure:{v:1,id:'f1',x:[-3,3],y:[-1,9],params:[{name:'a',min:0,max:2,value:1}],items:[{type:'function',y:'a*x^2',label:'y=ax^2'},{type:'point',id:'P',at:[1,1],movable:true}]},
};
describe('shared widget schemas (Draft 2020-12)',()=>{
  for(const type of Object.keys(valid) as WidgetType[]){
    it(`accepts valid ${type}`,()=>expect(parseWidget(type,JSON.stringify(valid[type]))).toEqual(valid[type]));
    it(`rejects invalid ${type} versions, ids and extra keys`,()=>{
      for(const patch of [{v:2},{id:'../bad'},{unexpected:true}])expect(()=>parseWidget(type,JSON.stringify({...valid[type],...patch}))).toThrow();
    });
  }
  it('enforces type-specific constraints',()=>{
    expect(()=>parseWidget('lincomb2d',JSON.stringify({...valid.lincomb2d,vectors:[]}))).toThrow();
    expect(()=>parseWidget('lincomb2d',JSON.stringify({...valid.lincomb2d,coeffs:[{step:0}]}))).toThrow();
    expect(()=>parseWidget('rowreduce',JSON.stringify({...valid.rowreduce,allow:['magic']}))).toThrow();
    expect(()=>parseWidget('rowreduce',JSON.stringify({...valid.rowreduce,goal:'diagonal'}))).toThrow();
    expect(()=>parseWidget('predict',JSON.stringify({...valid.predict,kind:'mcq'}))).toThrow();
    expect(()=>parseWidget('quiz',JSON.stringify({v:1,id:'q',prompt:'?',kind:'mcq'}))).toThrow();
    expect(()=>parseWidget('figure',JSON.stringify({...valid.figure,items:[]}))).toThrow();
    expect(()=>parseWidget('figure',JSON.stringify({...valid.figure,items:[{type:'spiral'}]}))).toThrow();
    expect(()=>parseWidget('figure',JSON.stringify({...valid.figure,items:[{type:'circle',center:[0,0]}]}))).toThrow();
    expect(()=>parseWidget('figure',JSON.stringify({...valid.figure,items:[{type:'point',at:[0,0],color:'pink'}]}))).toThrow();
  });
  it('reports bad JSON and unknown widget types',()=>{
    expect(()=>parseWidget('quiz','{"v":')).toThrow('JSON 无法解析');
    expect(()=>parseWidget('unknown' as WidgetType,'{}')).toThrow('未知组件');
  });
});
