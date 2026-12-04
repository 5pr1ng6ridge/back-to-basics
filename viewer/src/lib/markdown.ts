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
// Bookmarks keep the heading's source (`$A=LU$`), the page its rendered text; both must give the same id.
export function headingId(text:string):string { return `heading-${encodeURIComponent(text.replace(/[$`*]/g,'').trim())}`; }
// Obsidian accepts `$$\begin{aligned}` … `\end{aligned}$$`; remark-math only closes a block on a line of its own and would
// swallow the rest of the lesson. Put the delimiters of multi-line formulas on their own lines first.
export function splitDisplayMath(text:string):string {
  if(!text.includes('$$'))return text;
  const lines=text.split('\n'),out:string[]=[];
  let fence='',math=false;
  lines.forEach((line,i)=>{
    const [,prefix,body]=/^((?:[ \t]|>|(?:[-*+]|\d+[.)])[ \t]+)*)([^]*)$/.exec(line)!,pad=prefix.replace(/[^>\s]/g,' ');
    const mark=math?undefined:/^(`{3,}|~{3,})/.exec(body)?.[1];
    if(fence){if(mark?.startsWith(fence)&&!body.slice(mark.length).trim())fence='';out.push(line);return;}
    if(mark){fence=mark;out.push(line);return;}
    const at=body.indexOf('$$');
    if(math) {
      if(at<0){out.push(line);return;}
      const before=body.slice(0,at),after=body.slice(at+2);
      if(before.trim())out.push(prefix+before);
      out.push(pad+'$$');if(after.trim())out.push(pad+after.trimStart());
      math=false;return;
    }
    // Still being written (a streaming reply): leave it until the closing $$ arrives.
    if(at!==0||body.indexOf('$$',2)>=0||!lines.slice(i+1).some(l=>l.includes('$$'))){out.push(line);return;}
    math=true;out.push(prefix+'$$');if(body.slice(2).trim())out.push(pad+body.slice(2));
  });
  return out.join('\n');
}
