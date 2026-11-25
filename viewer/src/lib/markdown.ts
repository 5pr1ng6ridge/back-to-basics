import { defaultUrlTransform } from 'react-markdown';
export function parseCite(href:string):{sid:string; printed:string}|null {
  const match = /^cite:([^/\s?#]+)\/([^/\s?#]+)$/.exec(href);
  if (!match) return null;
  try { return {sid:decodeURIComponent(match[1]), printed:decodeURIComponent(match[2])}; } catch { return null; }
}
export function parseNodeLink(href:string):string|null {
  const match = /^node:([^\s/?#]+)$/.exec(href);
  if (!match) return null;
  try { return decodeURIComponent(match[1]); } catch { return null; }
}
export function nodeHref(id:string):string { return `/#/node/${encodeURIComponent(id)}`; }
export function urlTransform(url:string):string { return parseCite(url) || parseNodeLink(url)!==null ? url : defaultUrlTransform(url); }
export function headingId(text:string):string { return `heading-${encodeURIComponent(text)}`; }
