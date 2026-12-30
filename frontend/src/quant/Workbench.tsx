import { useEffect, useRef, useState } from 'react';
import { Answer } from './Answer';
import { Field, readPairs } from './Fields';
import type { About, Ask, Catalog, Param, Result, Strategy, Tool } from './types';

type Props = {
  tools: Tool[]; about: About; catalog: Catalog; ask: Ask; refresh: () => void;
  /** Settings that another page has filled in. */
  given: { do: string; args: Record<string, unknown> } | null;
  strategy: Strategy; setStrategy: (s: Strategy) => void;
  results: Record<string, Result>; onResult: (r: Result) => void; onKeep: (id: number) => void;
};

/** What a form starts with: the data that was used last, and the usual settings. */
function begin(tool: Tool, about: About): Record<string, unknown> {
  const last = about.now.datasets.length ? about.now.datasets : about.datasets.slice(0, 1).map((d) => d.id);
  const all = about.datasets.filter((d) => d.timeframe === about.datasets[0]?.timeframe).map((d) => d.id);
  return Object.fromEntries(tool.params.map((p) => [p.name, p.kind === 'dataset' ? (last[0] ?? '') : p.kind === 'datasets' ? (p.name === 'symbols' ? [] : last.length > 1 || !/correl|cointeg|compare|rolling|regress|pairs|optimise/.test(tool.do) ? last : all.slice(0, /correl|optimise/.test(tool.do) ? 6 : 2)) : p.default]));
}

const hidden = (p: Param) => !p.must && ['date', 'number', 'whole', 'choice', 'bool'].includes(p.kind);

/** The tools of one part of the workspace, each with a form and its latest result. */
export function Workbench({ tools, about, catalog, ask, refresh, given, strategy, setStrategy, results, onResult, onKeep }: Props) {
  const [at, setAt] = useState(given?.do ?? tools[0].do);
  const tool = tools.find((t) => t.do === at) ?? tools[0];
  const [forms, setForms] = useState<Record<string, Record<string, unknown>>>(() => (given ? { [given.do]: { ...begin(tool, about), ...given.args } } : {}));
  // The sensitivity and walk-forward tests share the values to try.
  const tries = Object.values(forms).find((f) => f.tries)?.tries;
  const values = forms[tool.do] ?? { ...begin(tool, about), ...(tries && tool.params.some((p) => p.name === 'tries') ? { tries } : {}) };
  const [busy, setBusy] = useState('');
  const [problem, setProblem] = useState('');
  const shown = useRef<HTMLDivElement>(null);
  const stop = useRef<(() => void) | null>(null);
  useEffect(() => () => stop.current?.(), []);

  const set = (name: string, value: unknown) => setForms((f) => ({ ...f, [tool.do]: { ...values, [name]: value } }));
  const run = async () => {
    setProblem('');
    setBusy('Working');
    const args = Object.fromEntries(
      tool.params
        .map((p) => [p.name, p.kind === 'strategy' ? strategy : p.kind === 'params' && typeof values[p.name] === 'string' ? readPairs(values[p.name] as string, p.name === 'tries') : values[p.name]] as const)
        .filter(([, v]) => v !== null && v !== undefined && v !== ''),
    );
    const job = ask<Result>(tool.do, args, (e) => e.say && setBusy(e.say));
    stop.current = job.stop;
    try {
      onResult(await job.answer);
      refresh();
      requestAnimationFrame(() => shown.current?.scrollIntoView({ block: 'start', behavior: 'smooth' }));
    } catch (error) {
      setProblem((error as Error).message);
    } finally {
      stop.current = null;
      setBusy('');
    }
  };
  const field = (p: Param) => (
    <Field key={`${tool.do} ${p.name}`} param={p} value={p.kind === 'strategy' ? strategy : values[p.name]} onChange={(v) => (p.kind === 'strategy' ? setStrategy(v as Strategy) : set(p.name, v))} datasets={about.datasets} catalog={catalog} strategies={about.strategies} />
  );
  const main = tool.params.filter((p) => !hidden(p));
  const more = tool.params.filter(hidden);
  const result = results[tool.do];
  return (
    <>
      {tools.length > 1 && (
        <div className="q-tabs" role="group" aria-label="Tools">
          {tools.map((t) => <button key={t.do} aria-pressed={t === tool} disabled={!!busy} onClick={() => { setAt(t.do); setProblem(''); }}>{t.title}</button>)}
        </div>
      )}
      <form className="q-form" onSubmit={(e) => { e.preventDefault(); void run(); }}>
        {tools.length === 1 && <h3>{tool.title}</h3>}
        <p className="hint">{tool.about}</p>
        {main.map(field)}
        {more.length > 0 && more.length <= 4 && <div className="q-grid">{more.map(field)}</div>}
        {more.length > 4 && <details><summary>More settings</summary><div className="q-grid">{more.map(field)}</div></details>}
        <div className="actions">
          <button className="send" disabled={!!busy}>{busy ? 'Working...' : tool.section === 'market' && tool.do === 'fetch' ? 'Get prices' : 'Run'}</button>
          {busy && <button type="button" onClick={() => stop.current?.()}>Stop</button>}
          <span className="hint" role="status">{busy && busy !== 'Working' ? `${busy}...` : ''}</span>
        </div>
        {problem && <p className="status" role="alert">{problem}</p>}
      </form>
      <div ref={shown} hidden={!result}>{result && <Answer key={result.experiment ?? `${result.do} ${result.title} ${result.seconds}`} result={result} onKeep={onKeep} />}</div>
    </>
  );
}
