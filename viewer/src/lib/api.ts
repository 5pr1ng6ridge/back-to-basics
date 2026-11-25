import type { Verdict } from './types';
export async function getJson<T>(url:string, signal?:AbortSignal):Promise<T> {
  const response = await fetch(url, {signal});
  if (!response.ok) {
    const data = await response.json().catch(() => null) as {error?:string}|null;
    throw new Error(data?.error ?? `请求失败 (${response.status})`);
  }
  return response.json() as Promise<T>;
}
export async function attempt(unit:string, item:string, kind:string, answer:unknown):Promise<Verdict> {
  const response = await fetch('api/attempt', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({unit,item,kind,answer})});
  if (!response.ok) throw new Error(`提交失败 (${response.status})，请重试`);
  return response.json() as Promise<Verdict>;
}
