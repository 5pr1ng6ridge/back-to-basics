import { describe,it,expect } from 'vitest';
import { Fraction as F } from '../src/lib/fraction';
import { applyRowOp,goalReached,matrixFrom,step,undo,type RowState } from '../src/lib/rowops';
const strings=(matrix:ReturnType<typeof matrixFrom>)=>matrix.map(row=>row.map(String));
describe('Fraction',()=>{
  it('parses and normalizes exact integers, fractions, decimals and exponents',()=>{
    for(const [source,want] of [['3','3'],['-3/2','-3/2'],['0.5','1/2'],['-.25','-1/4'],['6/-8','-3/4'],['0/3','0'],['1e-3','1/1000']])expect(F.parse(source).toString()).toBe(want);
    expect(new F(-6n,-8n).toString()).toBe('3/4');
  });
  it('calculates with bigints without rounding',()=>{
    const a=F.parse('1/3'),b=F.parse('1/6');
    expect(a.add(b).toString()).toBe('1/2');expect(a.sub(b).toString()).toBe('1/6');expect(a.mul(b).toString()).toBe('1/18');expect(a.div(b).toString()).toBe('2');
    expect(F.parse('9007199254740993').add(F.parse(1)).toString()).toBe('9007199254740994');
    expect(F.parse('0.1').add(F.parse('0.2')).toString()).toBe('3/10');
  });
  it('rejects malformed input and division by zero',()=>{for(const value of ['','1/0','1/2/3','abc','--1'])expect(()=>F.parse(value)).toThrow();expect(()=>new F(1n,0n)).toThrow();});
});
describe('row operations',()=>{
  it('reaches Strang U with l21=2, l31=-1 and l32=1, then undoes exactly',()=>{
    const original=matrixFrom([[2,4,-2],[4,9,-3],[-2,-3,7]]);
    let state:RowState={matrix:original,ops:[],history:[]};
    expect(goalReached(state.matrix,'upper')).toBe(false);
    state=step(state,{op:'eliminate',i:2,j:1,l:'2'});
    state=step(state,{op:'eliminate',i:3,j:1,l:'-1'});
    const beforeLast=state;
    state=step(state,{op:'eliminate',i:3,j:2,l:'1'});
    expect(strings(state.matrix)).toEqual([['2','4','-2'],['0','1','1'],['0','0','4']]);
    expect(state.ops.map(op=>op.l)).toEqual(['2','-1','1']);
    expect(goalReached(state.matrix,'upper')).toBe(true);expect(goalReached(state.matrix,'rref')).toBe(false);
    expect(undo(state)).toEqual(beforeLast);expect(strings(original)).toEqual([['2','4','-2'],['4','9','-3'],['-2','-3','7']]);
  });
  it('swaps and scales augmented rows with exact fractions',()=>{
    let m=matrixFrom([[1,2],[0,2]],[3,2]);
    m=applyRowOp(m,{op:'scale',i:2,l:'1/2'});m=applyRowOp(m,{op:'eliminate',i:1,j:2,l:'2'});
    expect(strings(m)).toEqual([['1','0','1'],['0','1','1']]);expect(goalReached(m,'rref')).toBe(true);
    expect(strings(applyRowOp(m,{op:'swap',i:1,j:2}))).toEqual([['0','1','1'],['1','0','1']]);
    expect(()=>applyRowOp(m,{op:'scale',i:1,l:'0'})).toThrow();expect(()=>applyRowOp(m,{op:'eliminate',i:1,j:1,l:'1'})).toThrow();
  });
  it('detects echelon and reduced echelon including rectangular and zero rows',()=>{
    for(const a of [[[0,1,2],[0,0,3]],[[1,2],[0,0]],[[0,0],[0,0]]])expect(goalReached(matrixFrom(a),'upper')).toBe(true);
    for(const a of [[[0,1],[1,0]],[[0,0],[0,1]],[[1,2],[2,4]],[[0,1],[0,2]]])expect(goalReached(matrixFrom(a),'upper')).toBe(false);
    expect(goalReached(matrixFrom([[0,1,0],[0,0,1],[0,0,0]]),'rref')).toBe(true);
    expect(goalReached(matrixFrom([[1,1],[0,1]]),'rref')).toBe(false);
    expect(()=>matrixFrom([[1],[1,2]])).toThrow();expect(()=>matrixFrom([[1],[2]],[1])).toThrow();
  });
});
