import { useEffect, useId, useState, useSyncExternalStore } from 'react';

// Mermaid is large, so it loads only when a page actually has a diagram.
type MermaidApi = typeof import('mermaid').default;
let loading: Promise<MermaidApi> | null = null;
const load = () => (loading ??= import('mermaid').then(m => m.default));

const query = typeof window !== 'undefined' && window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
const subscribe = (fn: () => void) => { query?.addEventListener('change', fn); return () => query?.removeEventListener('change', fn); };
const useDark = () => useSyncExternalStore(subscribe, () => !!query?.matches, () => false);

const font = 'Inter,"Noto Sans SC","PingFang SC","Microsoft YaHei",system-ui,sans-serif';
// The desk's beige palette (styles.css); diagrams follow the light/dark switch like the rest of the page.
const themes = {
  light: { background: '#fbf8f0', primaryColor: '#ece4d1', primaryBorderColor: '#6a4e3b', primaryTextColor: '#2b2720', secondaryColor: '#e9e1cc',
    tertiaryColor: '#fbf8f0', lineColor: '#6c6455', textColor: '#2b2720', mainBkg: '#ece4d1', nodeBorder: '#6a4e3b', clusterBkg: '#f5efe0',
    clusterBorder: '#e0d5bf', edgeLabelBackground: '#fbf8f0', noteBkgColor: '#f4e2bd', noteTextColor: '#2b2720', noteBorderColor: '#8a5410' },
  dark: { darkMode: true, background: '#23201b', primaryColor: '#302c24', primaryBorderColor: '#c9a88a', primaryTextColor: '#ebe4d4', secondaryColor: '#3e362d',
    tertiaryColor: '#23201b', lineColor: '#a59c8a', textColor: '#ebe4d4', mainBkg: '#302c24', nodeBorder: '#c9a88a', clusterBkg: '#1b1915',
    clusterBorder: '#38332a', edgeLabelBackground: '#23201b', noteBkgColor: '#3a3021', noteTextColor: '#ebe4d4', noteBorderColor: '#e3c07d' },
};
let renders = 0;

/** A ```mermaid fence in a lesson or note, drawn the way Obsidian draws it. */
export function Mermaid({ source }: { source: string }) {
  const dark = useDark();
  const base = useId().replace(/[^A-Za-z0-9_-]/g, '');
  const [svg, setSvg] = useState<string | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let alive = true;
    load().then(async mermaid => {
      mermaid.initialize({ startOnLoad: false, securityLevel: 'strict', theme: 'base', fontFamily: font,
        themeVariables: { ...(dark ? themes.dark : themes.light), fontFamily: font, fontSize: '14px' } });
      await mermaid.parse(source.trim());  // throws without leaving an error diagram in the page
      const { svg } = await mermaid.render(`mermaid-${base}-${++renders}`, source.trim());
      if (alive) { setSvg(svg); setError(''); }
    }).catch((e: unknown) => { if (alive) { setSvg(null); setError(e instanceof Error ? e.message : String(e)); } });
    return () => { alive = false; };
  }, [source, dark, base]);
  if (error) return <section className="widget-error" role="alert"><strong>流程图暂时无法显示</strong><p>{error.split('\n')[0]}</p><pre>{source}</pre></section>;
  if (!svg) return <pre className="mermaid-pending" aria-busy="true">{source}</pre>;
  // On a narrow screen a wide diagram scrolls sideways instead of shrinking its text below ~75 %.
  const natural = Number(/max-width:\s*([\d.]+)px/.exec(svg)?.[1]) || 0;
  return <figure className="mermaid-figure" style={natural ? { ['--mermaid-min' as string]: `${Math.round(natural * 0.75)}px` } : undefined}
    dangerouslySetInnerHTML={{ __html: svg }}/>;
}
