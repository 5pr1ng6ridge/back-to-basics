export function parseVector(text:string):string[] {
  const clean = text.trim().replace(/^\[/, '').replace(/\]$/, '').trim();
  if (!clean) throw new Error('请填写向量的分量');
  const values = clean.split(/\s*,\s*|\s+/).filter(Boolean);
  if (values.some(v => /[\[\]]/.test(v))) throw new Error('向量格式示例：1, -2');
  return values;
}
export function parseMatrix(text:string):string[][] {
  const clean = text.trim();
  if (!clean) throw new Error('请填写矩阵，每行一行');
  const rows = clean.split(/\r?\n/).filter(row => row.trim()).map(parseVector);
  if (rows.some(row => row.length !== rows[0].length)) throw new Error('矩阵每行的列数必须相同');
  return rows;
}
export function parseAnswer(kind:string, text:string, choices:string[], multi=false):unknown {
  if (kind === 'mcq') {
    if (!choices.length) throw new Error('请选择一个答案');
    return multi ? choices : choices[0];
  }
  if (!text.trim()) throw new Error('请先填写答案');
  if (kind === 'vector') return parseVector(text);
  if (kind === 'matrix') return parseMatrix(text);
  return text.trim();
}

// Inverse of the wire formats used by parseAnswer; keep editing in plain text.
export function answerToText(kind:string,answer:unknown):string {
  if(kind==='vector'&&Array.isArray(answer))return answer.map(String).join(', ');
  if(kind==='matrix'&&Array.isArray(answer))return answer.map(row=>Array.isArray(row)?row.map(String).join(', '):String(row)).join('\n');
  if(answer!==null&&typeof answer==='object'&&!Array.isArray(answer)) {
    // Tutor chat records may store {chat, viewer}; show what the learner typed in the viewer.
    const viewer=(answer as Record<string,unknown>).viewer;
    return viewer!==undefined?answerToText(kind,viewer):JSON.stringify(answer);
  }
  return answer==null?'':String(answer);
}
export function answerToSelection(answer:unknown):string[] {
  return answer==null?[]:Array.isArray(answer)?answer.map(String):[String(answer)];
}
