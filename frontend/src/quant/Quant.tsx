import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { phone } from '../phone/phone';
import { SkillLine } from '../skills/line';
import { Answer } from './Answer';
import { nameOf, StrategyFields, EXAMPLES } from './Fields';
import { offerWorker } from './pocket';
import { Research, type Turn } from './Research';
import { SettingsPage } from './SettingsPage';
import { Workbench } from './Workbench';
import './quant.css';
import type { About, Ask, Catalog, Result, Settings, Strategy } from './types';

const SECTIONS = [
  ['overview', 'Overview'], ['research', 'Research assistant'],
  ['market', 'Market data', 'Data'], ['explorer', 'Data explorer'], ['charts', 'Charts'], ['indicators', 'Indicators'],
  ['alpha', 'Alpha research', 'Research'], ['statistics', 'Statistical analysis'], ['derivatives', 'Derivatives'],
  ['builder', 'Strategy builder', 'Strategies'], ['backtesting', 'Backtesting'], ['portfolio', 'Portfolio analysis'], ['risk', 'Risk analysis'],
  ['saved', 'Saved experiments', 'Yours'], ['settings', 'Settings'],
] as const;
type Section = (typeof SECTIONS)[number][0];
const when = (at: string) => new Date(at).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' });

export default function Quant({ onClose }: { onClose: () => void }) {
  const line = useMemo(() => new SkillLine('quant'), []);
  const ask = useCallback<Ask>((what, args, event) => line.ask(what, args, event), [line]);
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [about, setAbout] = useState<About | null>(null);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [problem, setProblem] = useState('');
  const [section, setSection] = useState<Section>('overview');
  const [given, setGiven] = useState<{ do: string; args: Record<string, unknown> } | null>(null);
  const [strategy, setStrategy] = useState<Strategy>(EXAMPLES['Breakout on high volume']);
  const [results, setResults] = useState<Record<string, Result>>({});
  const [turns, setTurns] = useState<Turn[]>([]);
  const [model, setModel] = useState(() => localStorage.getItem('quant model') ?? 'glm');
  const [first, setFirst] = useState('');
  const [open, setOpen] = useState<Result | null>(null);
  const [menu, setMenu] = useState(false);
  const page = useRef<HTMLDivElement>(null);

  if (phone) offerWorker();
  const start = useCallback(() => {
    setProblem('');
    ask<{ catalog: Catalog; about: About; settings: Settings }>('open').answer.then(
      (o) => {
        setCatalog(o.catalog);
        setAbout(o.about);
        setSettings(o.settings);
        if (o.about.now.strategy) setStrategy(o.about.now.strategy);
      },
      (error: Error) => setProblem(error.message),
    );
  }, [ask]);
  useEffect(() => {
    start();
    return () => line.close();
  }, [line, start]);
  useEffect(() => void page.current?.scrollTo(0, 0), [section]);

  const refresh = useCallback(() => void ask<About>('about').answer.then(setAbout, () => {}), [ask]);
  const act = (what: string, args: object) => void ask<About>(what, args).answer.then(setAbout, (error: Error) => setProblem(error.message));
  const keep = (id: number) => act('.keep', { id });
  const go = (to: Section, tool: typeof given = null) => {
    setGiven(tool);
    setSection(to);
    setOpen(null);
    setProblem('');
    setMenu(false);
  };
  const again = (r: Result) => {
    const tool = catalog!.tools.find((t) => t.do === r.do);
    if (!tool) return;
    if (r.args.strategy) setStrategy(r.args.strategy as Strategy);
    setResults((all) => ({ ...all, [r.do]: r }));
    go(tool.section as Section, { do: r.do, args: r.args });
  };
  const openRun = (id: number, what = '.experiment') => ask<Result>(what, { id }).answer.then((r) => { setSection('saved'); setOpen(r); refresh(); page.current?.scrollTo(0, 0); }, (error: Error) => setProblem(error.message));

  const title = SECTIONS.find((s) => s[0] === section)![1];
  const ready = catalog && about && settings;
  return (
    <div className="quant">
      <header>
        <button className="q-menu" aria-expanded={menu} onClick={() => setMenu(!menu)}>Menu</button>
        <h1><i aria-hidden="true" />QUANT</h1>
        <span className="grow" />
        <button aria-label="Back to Kronos" onClick={onClose}>Back<span className="q-wide"> to Kronos</span></button>
      </header>
      <nav className={menu ? 'open' : ''} aria-label="QUANT">
        {SECTIONS.map(([id, name, group]) => (
          <div key={id}>
            {group && <h2>{group}</h2>}
            <button aria-pressed={section === id} disabled={!ready} onClick={() => go(id)}>{name}</button>
          </div>
        ))}
      </nav>
      <div className={`q-page at-${section}`} ref={page}>
        {!ready ? (
          <div className="q-opening">
            <p className="hint">{problem || 'Starting the calculations. The first time takes a few seconds...'}</p>
            {problem && <button onClick={start}>Try again</button>}
          </div>
        ) : (
          <>
            {section !== 'research' && <h2 className="q-title">{title}</h2>}
            {problem && <p className="status" role="alert">{problem}</p>}
            {section === 'overview' && (
              <>
                <form className="field q-start" onSubmit={(e) => { e.preventDefault(); const text = String(new FormData(e.currentTarget).get('text')).trim(); if (text) { setFirst(text); go('research'); } }}>
                  <input name="text" aria-label="Question" placeholder="Ask anything, such as: plot TCS with RSI and EMA 50" autoComplete="off" />
                  <button className="send pill">Ask</button>
                </form>
                <div className="q-cards">
                  <section className="q-card">
                    <h3>Saved prices</h3>
                    {about.datasets.length ? (
                      <ul>{about.datasets.slice(0, 8).map((d) => <li key={d.id}><button className="q-link" onClick={() => go('charts', { do: 'chart', args: { dataset: d.id } })}>{nameOf(d)}</button><small>to {d.last.slice(0, 10)}</small></li>)}</ul>
                    ) : (
                      <p className="hint">Nothing yet.</p>
                    )}
                    <button onClick={() => go('market')}>Get prices</button>
                  </section>
                  <section className="q-card">
                    <h3>Latest work</h3>
                    {about.experiments.length ? <ul>{[...about.experiments].sort((a, b) => b.id - a.id).slice(0, 8).map((x) => <li key={x.id}><button className="q-link" onClick={() => void openRun(x.id)}>{x.name}</button><small>{when(x.at)}</small></li>)}</ul> : <p className="hint">Every run is noted here with its data and settings, so it can be repeated.</p>}
                  </section>
                  <section className="q-card">
                    <h3>Models</h3>
                    <ul>{settings.models.map((m) => <li key={m.id}><span>{m.name}</span><small>{m.connected ? 'connected' : 'not connected'}</small></li>)}</ul>
                    <p className="hint">Calculations work without them.</p>
                    <button onClick={() => go('settings')}>Settings</button>
                  </section>
                </div>
                <Workbench tools={catalog.tools.filter((t) => t.section === 'overview')} {...{ about, catalog, ask, refresh, given: null, strategy, setStrategy, results }} onResult={(r) => setResults((all) => ({ ...all, [r.do]: r }))} onKeep={keep} />
              </>
            )}
            {section === 'research' && <Research {...{ ask, settings, turns, setTurns, refresh, first }} model={model} setModel={(m) => { setModel(m); localStorage.setItem('quant model', m); }} onSettings={() => go('settings')} onKeep={keep} onOpen={again} onFirst={() => setFirst('')} />}
            {section === 'settings' && <SettingsPage {...{ settings, setSettings, ask }} versions={catalog.versions} />}
            {section === 'builder' && (
              <div className="q-form">
                <p className="hint">Write the rules once. They are used in every test, and the example rules are only something to test.</p>
                <StrategyFields value={strategy} onChange={setStrategy} catalog={catalog} strategies={about.strategies} />
                <form className="actions" onSubmit={(e) => { e.preventDefault(); act('.save_strategy', { name: new FormData(e.currentTarget).get('name'), spec: strategy }); }}>
                  <input name="name" placeholder="Name" aria-label="Name of the strategy" required maxLength={80} />
                  <button>Save</button>
                  <button type="button" className="send" onClick={() => go('backtesting')}>Test it</button>
                </form>
                {Object.keys(about.strategies).length > 0 && (
                  <ul className="q-list">{Object.keys(about.strategies).map((n) => <li key={n}><span className="grow">{n}</span><button className="q-link" onClick={() => act('.delete_strategy', { name: n })}>Delete</button></li>)}</ul>
                )}
              </div>
            )}
            {section === 'saved' &&
              (open ? (
                <>
                  <div className="actions">
                    <button onClick={() => setOpen(null)}>All experiments</button>
                    {open.experiment && <button onClick={() => void openRun(open.experiment!, '.rerun')}>Run it again</button>}
                    <button onClick={() => again(open)}>Change settings</button>
                  </div>
                  <Answer key={open.experiment} result={open} onKeep={keep} />
                </>
              ) : (
                <>
                  <p className="hint">Each run is saved with its data's fingerprint, settings and versions. The newest 60 stay, and the ones you keep stay for good.</p>
                  <ul className="q-list">
                    {about.experiments.map((x) => (
                      <li key={x.id}>
                        <button className="q-link grow" onClick={() => void openRun(x.id)}>{x.name}</button>
                        {x.kept && <span className="q-tag established">Kept</span>}
                        <small>{when(x.at)}</small>
                        <button className="q-link" onClick={() => act(x.kept ? '.forget' : '.keep', { id: x.id })}>{x.kept ? 'Delete' : 'Keep'}</button>
                      </li>
                    ))}
                  </ul>
                </>
              ))}
            {catalog.tools.some((t) => t.section === section) && section !== 'overview' && (
              <Workbench key={section} tools={catalog.tools.filter((t) => t.section === section)} {...{ about, catalog, ask, refresh, given, strategy, setStrategy, results }} onResult={(r) => setResults((all) => ({ ...all, [r.do]: r }))} onKeep={keep} />
            )}
            {section === 'market' && about.datasets.length > 0 && (
              <section className="q-table">
                <header><h4>Saved prices</h4></header>
                <div>
                  <table>
                    <thead><tr><th>Symbol</th><th>Exchange</th><th>Provider</th><th>Bars</th><th>From</th><th>To</th><th>Adjusted for</th><th>Last update</th><th>Quality</th><th /></tr></thead>
                    <tbody>
                      {about.datasets.map((d) => (
                        <tr key={d.id} title={[d.name, d.source, ...d.problems].join('\n')}>
                          <td>{d.symbol}</td><td>{d.exchange}</td><td>{d.provider}</td><td>{d.rows.toLocaleString('en-IN')} × {d.timeframe}</td><td>{d.first.slice(0, 10)}</td><td>{d.last.slice(0, 10)}</td><td>{d.adjustment}</td><td>{when(d.fetched)}</td>
                          <td><span className={`q-tag ${d.grade}`}>{d.grade}</span></td>
                          <td><button className="q-link" onClick={() => act('.delete_data', { id: d.id })}>Delete</button></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            )}
          </>
        )}
      </div>
    </div>
  );
}
