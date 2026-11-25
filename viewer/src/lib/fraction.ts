function gcd(a:bigint,b:bigint):bigint { a=a<0n?-a:a; b=b<0n?-b:b; while(b) [a,b]=[b,a%b]; return a; }
export class Fraction {
  readonly n:bigint; readonly d:bigint;
  constructor(n:bigint|number, d:bigint|number=1n) {
    let numerator=BigInt(n), denominator=BigInt(d);
    if (!denominator) throw new Error('分母不能为 0');
    if(denominator<0n) {numerator=-numerator;denominator=-denominator;}
    const g=gcd(numerator,denominator); this.n=numerator/g;this.d=denominator/g;
  }
  static parse(value:string|number):Fraction {
    const text=String(value).trim();
    if(text.includes('/')) {
      const parts=text.split('/'); if(parts.length!==2) throw new Error('请输入整数、小数或分数，例如 -3/2');
      return Fraction.parse(parts[0]).div(Fraction.parse(parts[1]));
    }
    const m=/^([+-]?)(\d+(?:\.\d*)?|\.\d+)(?:e([+-]?\d+))?$/i.exec(text);
    if(!m) throw new Error('请输入整数、小数或分数，例如 -3/2');
    const [whole,decimal='']=m[2].split('.'); const exp=Number(m[3]??0)-decimal.length;
    if(Math.abs(exp)>1000) throw new Error('数值过大');
    const n=BigInt((whole||'0')+decimal)*(m[1]==='-'?-1n:1n);
    return exp>=0?new Fraction(n*10n**BigInt(exp)):new Fraction(n,10n**BigInt(-exp));
  }
  add(b:Fraction):Fraction{return new Fraction(this.n*b.d+b.n*this.d,this.d*b.d);}
  sub(b:Fraction):Fraction{return new Fraction(this.n*b.d-b.n*this.d,this.d*b.d);}
  mul(b:Fraction):Fraction{return new Fraction(this.n*b.n,this.d*b.d);}
  div(b:Fraction):Fraction{return new Fraction(this.n*b.d,this.d*b.n);}
  get zero():boolean{return this.n===0n;}
  get one():boolean{return this.n===this.d;}
  toString():string{return this.d===1n?String(this.n):`${this.n}/${this.d}`;}
}
