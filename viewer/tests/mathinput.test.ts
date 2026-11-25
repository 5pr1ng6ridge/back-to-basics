import { describe, expect, it } from 'vitest';
import katex from 'katex';
import { answerPreview, applySnippet, exprToTex, insideMath } from '../src/lib/mathinput';
describe('plain input to TeX preview',()=>{
  it('turns SymPy-style input into the TeX the learner expects',()=>{
    const cases:[string,string][]=[
      ['3/2','\\frac{3}{2}'],['-0.5','-0.5'],['sqrt(2)/2','\\frac{\\sqrt{2}}{2}'],['(x-1)*(x+1)','\\left(x-1\\right)\\cdot \\left(x+1\\right)'],
      ['x^2-1','x^{2}-1'],['x**(1/2)','x^{\\frac{1}{2}}'],['2pi','2\\pi'],['2x/3','\\frac{2x}{3}'],['(a+b)/(c-d)','\\frac{a+b}{c-d}'],
      ['cos(theta)','\\cos\\left(\\theta\\right)'],['abs(x)','\\left|x\\right|'],['b_1+b2','b_{1}+b_{2}'],['2^-1','2^{-1}'],['−3×2','-3\\cdot 2'],['exp(x)','e^{x}'],
    ];
    for(const [input,tex] of cases)expect(exprToTex(input),input).toBe(tex);
  });
  it('keeps TeX input and strips $ delimiters; reports unparseable input',()=>{
    expect(exprToTex('\\frac{3}{2}')).toBe('\\frac{3}{2}');expect(exprToTex('$\\sqrt{2}$')).toBe('\\sqrt{2}');expect(exprToTex('$x^2$')).toBe('x^{2}');
    for(const bad of ['(1+2','3/','1 ; 2','sqrt(']) expect(exprToTex(bad),bad).toBeNull();
  });
  it('previews vectors and matrices exactly as they will be split for submission',()=>{
    expect(answerPreview('vector','1, -2')).toEqual({tex:'\\begin{bmatrix}1\\\\-2\\end{bmatrix}'});
    // A space inside a component splits it: the preview shows three entries, not two.
    expect(answerPreview('vector','sqrt(2) / 2, 1')).toEqual({error:'无法识别 “/”'});
    expect(answerPreview('matrix','1 0\n1/2, 1')).toEqual({tex:'\\begin{bmatrix}1&0\\\\\\frac{1}{2}&1\\end{bmatrix}'});
    expect(answerPreview('matrix','1 2\n3')).toEqual({error:'矩阵每行的列数必须相同'});
    expect(answerPreview('numeric','')).toBeNull();expect(answerPreview('text','$x$')).toBeNull();
  });
  it('produces TeX that KaTeX accepts',()=>{
    for(const input of ['3/2','sqrt(x^2+1)/(2a)','sin(x)^2+cos(x)^2','floor(x)','-(a+b)^2','1/2x'])
      expect(()=>katex.renderToString(exprToTex(input)!,{throwOnError:true}),input).not.toThrow();
  });
});
describe('math toolbar insertion',()=>{
  it('tracks whether the caret is inside $…$ or $$…$$',()=>{
    expect(insideMath('a $x',4)).toBe(true);expect(insideMath('a $x$ b',7)).toBe(false);expect(insideMath('$$\nx',4)).toBe(true);
    expect(insideMath('\\$ a',3)).toBe(false);expect(insideMath('$x$$y',5)).toBe(true);
  });
  it('wraps symbols in $ outside math and fills slots with the selection',()=>{
    expect(applySnippet('设 ',2,2,'\\frac{#}{#}')).toEqual({text:'设 $\\frac{}{}$',caret:9});
    expect(applySnippet('$a+b$',1,4,'\\frac{#}{#}')).toEqual({text:'$\\frac{a+b}{}$',caret:12});
    expect(applySnippet('$x$',2,2,'\\cdot ')).toEqual({text:'$x\\cdot $',caret:8});
    expect(applySnippet('a+b',0,3,'$#$')).toEqual({text:'$a+b$',caret:5});
    expect(applySnippet('',0,0,'$#$')).toEqual({text:'$$',caret:1});
    expect(applySnippet('$v$',1,2,'\\|#\\|')).toEqual({text:'$\\|v\\|$',caret:6});
    expect(applySnippet('',0,0,'\\theta ')).toEqual({text:'$\\theta$',caret:8});
  });
});
