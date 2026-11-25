import katex from 'katex';
let input = '';
try {
  for await (const chunk of process.stdin) input += chunk;
  const items = JSON.parse(input);
  if (!Array.isArray(items) || items.some(item => !item || typeof item.tex !== 'string' || typeof item.display !== 'boolean')) throw new Error('Expected [{tex: string, display: boolean}, ...]');
  const results = items.map((item, i) => {
    try { katex.renderToString(item.tex, {displayMode:item.display, throwOnError:true, strict:'ignore'}); return {i,error:null}; }
    catch(error) { return {i,error:error.message}; }
  });
  process.stdout.write(JSON.stringify(results));
} catch(error) { process.stderr.write(`Invalid input: ${error.message}\n`); process.exitCode = 1; }
