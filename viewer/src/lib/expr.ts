// Expressions in widget:figure (schemas/widgets/figure-expr.md). The server implements the same grammar;
// both must pass schemas/widgets/figure-expr.cases.json.
export type Env = Readonly<Record<string, number>>;
export type Evaluate = (env: Env) => number | null;
type Node = (env: Env) => number;

const FUNCS: Record<string, [number, (...a: number[]) => number]> = {
  sin: [1, Math.sin], cos: [1, Math.cos], tan: [1, Math.tan], asin: [1, Math.asin], acos: [1, Math.acos], atan: [1, Math.atan],
  sinh: [1, Math.sinh], cosh: [1, Math.cosh], tanh: [1, Math.tanh], exp: [1, Math.exp], ln: [1, Math.log],
  log10: [1, Math.log10], log2: [1, Math.log2], sqrt: [1, Math.sqrt], abs: [1, Math.abs], floor: [1, Math.floor],
  ceil: [1, Math.ceil], sign: [1, Math.sign],
  atan2: [2, Math.atan2], min: [2, Math.min], max: [2, Math.max], mod: [2, (a, b) => a - b * Math.floor(a / b)],
};
const CONSTANTS: Record<string, number> = { pi: Math.PI, e: Math.E };
export const RESERVED = new Set(['x', 't', ...Object.keys(CONSTANTS), ...Object.keys(FUNCS), 'log']);

type Token = { kind: 'num'; value: number; text: string } | { kind: 'name'; text: string } | { kind: 'op' | '(' | ')' | ','; text: string };

function tokenize(src: string): Token[] {
  const tokens: Token[] = [];
  let i = 0;
  while (i < src.length) {
    const rest = src.slice(i);
    const space = /^\s+/.exec(rest);
    if (space) { i += space[0].length; continue; }
    const num = /^(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?/.exec(rest);
    if (num) { tokens.push({ kind: 'num', value: Number(num[0]), text: num[0] }); i += num[0].length; continue; }
    const name = /^[A-Za-z][A-Za-z0-9_]*(?:\.[xy](?![A-Za-z0-9_]))?/.exec(rest);
    if (name) { tokens.push({ kind: 'name', text: name[0] }); i += name[0].length; continue; }
    const c = src[i];
    if ('+-*/^'.includes(c)) tokens.push({ kind: 'op', text: c });
    else if (c === '(' || c === ')' || c === ',') tokens.push({ kind: c, text: c });
    else throw new Error(`无法识别的字符 ${c}`);
    i += 1;
  }
  return tokens;
}

/** Compile an expression; `names` are the variables it may use besides pi and e. Non-finite results come out as null. */
export function compileExpr(src: string | number, names: Iterable<string>): Evaluate {
  if (typeof src === 'number') return () => (Number.isFinite(src) ? src : null);
  const text = src.trim();
  if (!text) throw new Error('表达式为空');
  const allowed = new Set(names);
  const tokens = tokenize(src);
  let pos = 0;
  const peek = () => tokens[pos];
  const startsAtom = (t: Token | undefined) => !!t && (t.kind === 'num' || t.kind === 'name' || t.kind === '(');
  const incomplete = () => new Error(`表达式不完整：${text}`);

  function sum(): Node {
    let left = product();
    for (let t = peek(); t?.kind === 'op' && (t.text === '+' || t.text === '-'); t = peek()) {
      pos += 1;
      const a = left, b = product();
      left = t.text === '+' ? env => a(env) + b(env) : env => a(env) - b(env);
    }
    return left;
  }
  function product(): Node {
    let left = unary();
    for (let t = peek(); t?.kind === 'op' && (t.text === '*' || t.text === '/'); t = peek()) {
      pos += 1;
      const a = left, b = unary();
      left = t.text === '*' ? env => a(env) * b(env) : env => a(env) / b(env);
    }
    return left;
  }
  function unary(): Node {
    const t = peek();
    if (t?.kind === 'op' && (t.text === '+' || t.text === '-')) {
      pos += 1;
      const a = unary();
      return t.text === '-' ? env => -a(env) : a;
    }
    return power();
  }
  function power(): Node {
    const base = atom();
    const t = peek();
    if (t?.kind === 'op' && t.text === '^') {
      pos += 1;
      const exponent = unary();
      return env => Math.pow(base(env), exponent(env));
    }
    return base;
  }
  function closeParen() {
    const t = peek();
    if (t?.kind === ')') { pos += 1; return; }
    if (t?.kind === ',') throw new Error('逗号只能用在函数参数里');
    if (startsAtom(t)) throw new Error(`乘号不能省略：${text}`);
    throw new Error('括号不配对');
  }
  function atom(): Node {
    const t = peek();
    if (!t || !startsAtom(t)) throw incomplete();
    pos += 1;
    if (t.kind === 'num') { const v = t.value; return () => v; }
    if (t.kind === '(') { const inner = sum(); closeParen(); return inner; }
    const name = t.text;
    if (name === 'log') throw new Error('不支持 log：请写 ln、log10 或 log2');
    const fn = FUNCS[name];
    if (fn) {
      if (peek()?.kind !== '(') throw new Error(`${name} 后面要跟括号`);
      pos += 1;
      const args: Node[] = [sum()];
      while (peek()?.kind === ',') { pos += 1; args.push(sum()); }
      closeParen();
      const [arity, f] = fn;
      if (args.length !== arity) throw new Error(`${name} 需要 ${arity} 个参数`);
      return arity === 1 ? env => f(args[0](env)) : env => f(args[0](env), args[1](env));
    }
    if (name in CONSTANTS) { const v = CONSTANTS[name]; return () => v; }
    if (allowed.has(name)) return env => env[name] ?? NaN;
    if (peek()?.kind === '(') throw new Error(`未知函数 ${name}`);
    throw new Error(`未知名称 ${name}`);
  }

  const root = sum();
  const left = peek();
  if (left) {
    if (left.kind === ')') throw new Error('括号不配对');
    if (left.kind === ',') throw new Error('逗号只能用在函数参数里');
    if (startsAtom(left)) throw new Error(`乘号不能省略：${text}`);
    throw incomplete();
  }
  return env => { const v = root(env); return Number.isFinite(v) ? v : null; };
}
