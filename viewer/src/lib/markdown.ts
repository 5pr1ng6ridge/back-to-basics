import { defaultUrlTransform } from 'react-markdown';
export function parseCite(href:string):{sid:string; printed:string}|null {
  const match = /^cite:([^/\s?#]+)\/([^/\s?#]+)$/.exec(href);
  if (!match) return null;
  try { return {sid:decodeURIComponent(match[1]), printed:decodeURIComponent(match[2])}; } catch { return null; }
}
export function urlTransform(url:string):string { return parseCite(url) ? url : defaultUrlTransform(url); }
export function headingId(text:string):string { return `heading-${encodeURIComponent(text)}`; }
