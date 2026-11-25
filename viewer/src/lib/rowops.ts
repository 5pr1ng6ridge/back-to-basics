import { Fraction as F } from './fraction';
export type Matrix=F[][];
// Wire indices are 1-based, matching the lesson/API notation.
export interface RowOp { op:'eliminate'|'swap'|'scale'; i:number; j?:number; l?:string }
export interface RowState { matrix:Matrix; ops:RowOp[]; history:Matrix[] }
export function matrixFrom(A:(string|number)[][],b?:(string|number)[]):Matrix {
  if(!A.length||!A[0].length||A.some(row=>row.length!==A[0].length))throw new Error('矩阵各行必须等长');
  if(b&&b.length!==A.length)throw new Error('b 的长度必须等于 A 的行数');
  return A.map((row,i)=>[...row,...(b?[b[i]]:[])].map(F.parse));
}
export function applyRowOp(matrix:Matrix, op:RowOp):Matrix {
  const next=matrix.map(row=>[...row]); const i=op.i-1, j=(op.j??0)-1;
  if(!Number.isInteger(i)||!next[i])throw new Error('请选择有效的行');
  if(op.op==='swap'||op.op==='eliminate') {
    if(!Number.isInteger(j)||!next[j]||i===j)throw new Error('请选择两个不同的行');
  }
  if(op.op==='swap') [next[i],next[j]]=[next[j],next[i]];
  else {
    const l=F.parse(op.l??'');
    if(op.op==='scale'&&l.zero)throw new Error('缩放因子不能为 0');
    next[i]=next[i].map((v,k)=>op.op==='scale'?v.mul(l):v.sub(l.mul(next[j][k])));
  }
  return next;
}
export function step(state:RowState,op:RowOp):RowState {return {matrix:applyRowOp(state.matrix,op),ops:[...state.ops,op],history:[...state.history,state.matrix]};}
export function undo(state:RowState):RowState {return state.history.length?{matrix:state.history.at(-1)!,ops:state.ops.slice(0,-1),history:state.history.slice(0,-1)}:state;}
export function pivots(matrix:Matrix):number[] {return matrix.map(row=>row.findIndex(v=>!v.zero));}
export function goalReached(matrix:Matrix,goal:'upper'|'rref'):boolean {
  let last=-1,zeroSeen=false;
  const ps=pivots(matrix);
  for(let i=0;i<matrix.length;i++) {
    const p=ps[i]; if(p<0){zeroSeen=true;continue;}
    if(zeroSeen||p<=last)return false; last=p;
    if(goal==='rref'&&(!matrix[i][p].one||matrix.some((row,j)=>j!==i&&!row[p].zero)))return false;
  }
  return true;
}
