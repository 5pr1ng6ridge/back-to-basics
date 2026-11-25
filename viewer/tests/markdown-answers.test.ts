import { describe,it,expect } from 'vitest';
import { parseCite,urlTransform,headingId } from '../src/lib/markdown';
import { parseVector,parseMatrix,parseAnswer } from '../src/lib/answers';
describe('citations and URL transform',()=>{
  it('preserves cite links and decodes sid/printed labels',()=>{
    expect(parseCite('cite:strang/78')).toEqual({sid:'strang',printed:'78'});
    expect(parseCite('cite:book/2-45')).toEqual({sid:'book',printed:'2-45'});
    expect(parseCite('cite:book/iv')).toEqual({sid:'book',printed:'iv'});
    expect(parseCite('cite:book/%E5%89%8D%E8%A8%80')).toEqual({sid:'book',printed:'前言'});
    expect(urlTransform('cite:strang/78')).toBe('cite:strang/78');
    for(const url of ['https://example.com/a','/relative','mailto:a@example.com'])expect(urlTransform(url)).toBe(url);
  });
  it('rejects malformed cites and unsafe schemes',()=>{
    for(const href of ['cite:/78','cite:book/1/2','cite:book/%ZZ','https://example.com'])expect(parseCite(href)).toBeNull();
    expect(urlTransform('javascript:alert(1)')).toBe('');expect(urlTransform('data:text/html,test')).toBe('');
    expect(headingId('先看列向量')).toBe('heading-%E5%85%88%E7%9C%8B%E5%88%97%E5%90%91%E9%87%8F');
  });
});
describe('quiz answers',()=>{
  it('parses vectors and preserves exact entries as strings',()=>{
    expect(parseVector('1, -2')).toEqual(['1','-2']);expect(parseVector('[1,-2]')).toEqual(['1','-2']);expect(parseVector('1/2  0.5')).toEqual(['1/2','0.5']);
  });
  it('parses rectangular matrices from lines and spaces/commas',()=>{
    expect(parseMatrix('1 0\n0, -2')).toEqual([['1','0'],['0','-2']]);
    expect(()=>parseMatrix('1 2\n3')).toThrow();expect(()=>parseVector('')).toThrow();
  });
  it('uses the contract answer shape',()=>{
    expect(parseAnswer('vector','[1,-2]',[])).toEqual(['1','-2']);expect(parseAnswer('matrix','1 0\n0 1',[])).toEqual([['1','0'],['0','1']]);expect(parseAnswer('numeric',' 3/2 ',[])).toBe('3/2');expect(parseAnswer('mcq','',['a'])).toBe('a');expect(parseAnswer('mcq','',['a','c'],true)).toEqual(['a','c']);expect(()=>parseAnswer('mcq','',[])).toThrow();
  });
});

import { answerToText as restoreText } from '../src/lib/answers';
describe('restored answer text',()=>{
  it('uses the viewer part of a combined chat record and never prints [object Object]',()=>{
    expect(restoreText('text',{chat:'口头补充',viewer:'0，因为模在分母上'})).toBe('0，因为模在分母上');
    expect(restoreText('vector',{viewer:['5','5']})).toBe('5, 5');
    expect(restoreText('text',{chat:'只在对话里'})).toBe('{"chat":"只在对话里"}');
  });
});
