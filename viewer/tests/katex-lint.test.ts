import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import os from 'node:os';
import { describe,it,expect } from 'vitest';
const script=fileURLToPath(new URL('../scripts/katex-lint.mjs',import.meta.url));
function run(input:string){return spawnSync(process.execPath,[script],{cwd:os.tmpdir(),input,encoding:'utf8',timeout:10000});}
describe('katex-lint CLI',()=>{
  it('works from another cwd and returns per-item errors with exit 0',()=>{
    const output=run(JSON.stringify([{tex:'x^2+\\frac{1}{2}',display:false},{tex:'\\frac{',display:true},{tex:'\\text{中文：消元}',display:false}]));
    expect(output.status).toBe(0);const rows=JSON.parse(output.stdout);expect(rows[0]).toEqual({i:0,error:null});expect(rows[1].error).toMatch(/KaTeX parse error/);expect(rows[2]).toEqual({i:2,error:null});
  });
  it('only exits nonzero for invalid input',()=>{for(const input of ['not json','{}','[{"tex":3,"display":false}]','[{"tex":"x"}]'])expect(run(input).status).not.toBe(0);});
});
