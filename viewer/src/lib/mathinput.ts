import { parseMatrix, parseVector } from './answers';
// Preview of what the server will parse: plain SymPy-style input (3/2, sqrt(2), x^2, pi) becomes TeX;
// anything containing a backslash is already TeX and is shown as typed.
interface Node {tex:string; prec:number; inner?:string}
const SUM=0,PRODUCT=1,UNARY=2,POWER=3,ATOM=4;
const GREEK=new Set(['alpha','beta','gamma','delta','epsilon','zeta','eta','theta','iota','kappa','lambda','mu','nu','xi','rho','sigma','tau','phi','chi','psi','omega','Gamma','Delta','Theta','Lambda','Xi','Sigma','Phi','Psi','Omega']);
const NAMED:Record<string,string>={pi:'\\pi',E:'e',I:'i',oo:'\\infty',inf:'\\infty',infinity:'\\infty'};
const FUNCTIONS:Record<string,string>={sin:'\\sin',cos:'\\cos',tan:'\\tan',asin:'\\arcsin',acos:'\\arccos',atan:'\\arctan',sinh:'\\sinh',cosh:'\\cosh',tanh:'\\tanh',log:'\\ln',ln:'\\ln',sign:'\\operatorname{sign}'};
const TOKEN=/\s*(?:(\d+\.?\d*|\.\d+)|([^\W\d]\w*)|(\*\*|[-+*/^(),[\]]))/uy;
function tokenize(text:string):string[] {
  const tokens:string[]=[];TOKEN.lastIndex=0;
  const clean=text.replace(/−/g,'-').replace(/[×·]/g,'*').replace(/÷/g,'/').replace(/π/g,'pi').trimEnd();
  while(TOKEN.lastIndex<clean.length){
    const match=TOKEN.exec(clean);
    if(!match)throw new Error('unexpected');
    tokens.push(match[1]??match[2]??match[3]);
  }
  return tokens;
}
const bare=(node:Node)=>node.inner??node.tex;
function name(id:string):string {
  if(NAMED[id])return NAMED[id];
  const sub=/^([^\W\d_]+)_?(\d+)$/u.exec(id)??/^([^\W\d_]+)_(\w+)$/u.exec(id);
  if(sub)return `${name(sub[1])}_{${sub[2]}}`;
  if(GREEK.has(id))return `\\${id}`;
  return id;
}
function parse(tokens:string[]):string {
  let i=0;
  const peek=()=>tokens[i],take=()=>tokens[i++];
  const expect=(value:string)=>{if(take()!==value)throw new Error(`expected ${value}`);};
  function sum():Node {
    let left=product();
    while(peek()==='+'||peek()==='-'){const op=take();const right=product();left={tex:`${left.tex}${op}${right.tex}`,prec:SUM};}
    return left;
  }
  function startsOperand(token:string|undefined) {return token!==undefined&&(token==='('||/^[\d.]|^[^\W\d]/u.test(token));}
  function product():Node {
    let left=unary();
    for(;;){
      const token=peek();
      if(token==='*'){take();const right=unary();left={tex:`${left.tex}\\cdot ${right.tex}`,prec:PRODUCT};}
      else if(token==='/'){take();const right=unary();left={tex:`\\frac{${bare(left)}}{${bare(right)}}`,prec:ATOM};}
      else if(startsOperand(token)){
        const right=power();
        // 2 3 would read as 23; keep a visible dot between adjacent numbers.
        const dot=/\d$/.test(left.tex)&&/^\d/.test(right.tex);
        left={tex:`${left.tex}${dot?'\\cdot ':''}${right.tex}`,prec:PRODUCT};
      }
      else return left;
    }
  }
  function unary():Node {
    if(peek()==='-'){take();const value=unary();return {tex:`-${value.prec<PRODUCT?`\\left(${value.tex}\\right)`:value.tex}`,prec:UNARY};}
    if(peek()==='+'){take();return unary();}
    return power();
  }
  function power():Node {
    const base=primary();
    if(peek()==='^'||peek()==='**'){
      take();const exponent=unary();
      const tex=base.prec<ATOM||/[_^]/.test(base.tex)&&!base.inner?`\\left(${base.tex}\\right)`:base.tex;
      return {tex:`${tex}^{${bare(exponent)}}`,prec:POWER};
    }
    return base;
  }
  function args():Node[] {
    expect('(');const list=[sum()];
    while(peek()===','){take();list.push(sum());}
    expect(')');return list;
  }
  function primary():Node {
    const token=take();
    if(token===undefined)throw new Error('incomplete');
    if(/^[\d.]/.test(token))return {tex:token,prec:ATOM};
    if(token==='('){const value=sum();expect(')');return {tex:`\\left(${value.tex}\\right)`,prec:ATOM,inner:value.tex};}
    if(token==='['){const list=[sum()];while(peek()===','){take();list.push(sum());}expect(']');return {tex:`\\left[${list.map(n=>n.tex).join(',\\ ')}\\right]`,prec:ATOM};}
    if(!/^[^\W\d]/u.test(token))throw new Error(`unexpected ${token}`);
    if(peek()==='('){
      const call=(open:string,close:string)=>{const [value]=args();return {tex:`${open}${value.tex}${close}`,prec:ATOM};};
      switch(token){
        case 'sqrt':{const [value]=args();return {tex:`\\sqrt{${value.tex}}`,prec:ATOM};}
        case 'abs':case 'Abs':return call('\\left|','\\right|');
        case 'floor':return call('\\left\\lfloor ','\\right\\rfloor');
        case 'ceiling':return call('\\left\\lceil ','\\right\\rceil');
        case 'exp':{const [value]=args();return {tex:`e^{${value.tex}}`,prec:ATOM};}
      }
      if(FUNCTIONS[token]){const list=args();return {tex:`${FUNCTIONS[token]}\\left(${list.map(n=>n.tex).join(',')}\\right)`,prec:ATOM};}
    }
    return {tex:name(token),prec:ATOM};
  }
  const result=sum();
  if(i<tokens.length)throw new Error(`unexpected ${tokens[i]}`);
  return result.tex;
}
function stripDollars(text:string) {return text.trim().replace(/^\$\$([\s\S]*)\$\$$/,'$1').replace(/^\$([\s\S]*)\$$/,'$1').trim();}
export function exprToTex(text:string):string|null {
  const clean=stripDollars(text);
  if(!clean)return '';
  if(clean.includes('\\'))return clean;
  try {return parse(tokenize(clean));} catch {return null;}
}
export type Preview = {tex:string}|{error:string}|null;
const column=(cells:string[])=>`\\begin{bmatrix}${cells.join('\\\\')}\\end{bmatrix}`;
function cell(text:string) {const tex=exprToTex(text);if(tex===null)throw new Error(`无法识别 “${text}”`);return tex;}
export function answerPreview(kind:string,text:string):Preview {
  if(!text.trim())return null;
  try {
    if(kind==='numeric'||kind==='expr'){const tex=exprToTex(text);return tex===null?{error:'无法预览：检查括号与运算符'}:{tex};}
    if(kind==='vector')return {tex:column(parseVector(text).map(cell))};
    if(kind==='matrix')return {tex:`\\begin{bmatrix}${parseMatrix(text).map(row=>row.map(cell).join('&')).join('\\\\')}\\end{bmatrix}`};
  } catch(e) {return {error:(e as Error).message};}
  return null;
}

// Math toolbar for free-text answers. "#" marks slots: the selection fills the first one, the caret goes to the next.
export interface Snippet {label:string; tex:string; insert:string}
export function insideMath(text:string,at:number):boolean {
  let open:''|'$'|'$$'='';
  for(let i=0;i<at;i++){
    if(text[i]==='\\'){i++;continue;}
    if(text[i]!=='$')continue;
    const mark:'$'|'$$'=open!=='$'&&text[i+1]==='$'&&i+1<at?'$$':'$';
    if(mark==='$$')i++;
    open=open===mark?'':open||mark;
  }
  return open!=='';
}
export function applySnippet(text:string,start:number,end:number,insert:string):{text:string;caret:number} {
  const selection=text.slice(start,end);
  // Symbols typed outside $…$ would show as raw TeX, so they bring their own delimiters.
  const template=!insert.startsWith('$')&&!insideMath(text,start)?`$${insert.trimEnd()}$`:insert;
  const first=template.indexOf('#');
  if(first<0)return {text:text.slice(0,start)+template+text.slice(end),caret:start+template.length};
  const before=template.slice(0,first),after=template.slice(first+1),rest=after.replace(/#/g,''),next=after.indexOf('#');
  const caret=start+before.length+(!selection?0:selection.length+(next>=0?next:rest.length));
  return {text:text.slice(0,start)+before+selection+rest+text.slice(end),caret};
}
