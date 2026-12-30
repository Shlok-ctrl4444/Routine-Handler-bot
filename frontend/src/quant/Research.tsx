import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Answer } from './Answer';
import type { Ask, Result, Said, Settings } from './types';

export type Turn = { id: number; asked: string; results: Result[]; said?: Said; problem?: string };
type Props = {
  ask: Ask; settings: Settings; turns: Turn[]; setTurns: (change: (t: Turn[]) => Turn[]) => void; model: string; setModel: (id: string) => void;
  onSettings: () => void; onKeep: (id: number) => void; onOpen: (r: Result) => void; refresh: () => void; first: string; onFirst: () => void;
};
const TRY = [
  'Fetch five years of RELIANCE data, calculate RSI, EMA 20, EMA 50 and MACD, then plot everything',
  'Investigate whether RELIANCE and TCS have a cointegrated relationship',
  'Calculate the 20-day realised volatility of RELIANCE over the last three years and plot it',
  'Build and backtest a volume-based alpha strategy on TCS',
];

/** Bold, code, lists and headings from a model's answer. Everything else stays text, so nothing in it can become part of the page. */
function Prose({ text }: { text: string }) {
  const inline = (s: string) => s.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((p, i) => (p.startsWith('**') ? <b key={i}>{p.slice(2, -2)}</b> : p.startsWith('`') && p.length > 2 ? <code key={i}>{p.slice(1, -1)}</code> : p));
  return (
    <>
      {text.split(/```\w*\n?/).map((part, i) =>
        i % 2 ? (
          <pre key={i}><code>{part.trimEnd()}</code></pre>
        ) : (
          part.split(/\n{2,}/).filter((p) => p.trim()).map((p, k) => {
            const lines = p.split('\n').filter((l) => l.trim());
            if (lines.every((l) => /^\s*([-*•]|\d+[.)])\s/.test(l))) return <ul key={`${i} ${k}`}>{lines.map((l, n) => <li key={n}>{inline(l.replace(/^\s*([-*•]|\d+[.)])\s+/, ''))}</li>)}</ul>;
            return <p key={`${i} ${k}`}>{lines.map((l, n) => <span key={n}>{n > 0 && <br />}{/^#{1,6}\s/.test(l) ? <b>{l.replace(/^#+\s*/, '')}</b> : inline(l)}</span>)}</p>;
          })
        ),
      )}
    </>
  );
}

export function Research({ ask, settings, turns, setTurns, model, setModel, onSettings, onKeep, onOpen, refresh, first, onFirst }: Props) {
  const [text, setText] = useState('');
  const [busy, setBusy] = useState('');
  const stop = useRef<(() => void) | null>(null);
  const newest = useRef<HTMLElement>(null);
  // Each question comes to the top, with its answer below it.
  useEffect(() => void newest.current?.scrollIntoView({ block: 'start' }), [turns.length]);
  const change = (id: number, more: (t: Turn) => Partial<Turn>) => setTurns((all) => all.map((t) => (t.id === id ? { ...t, ...more(t) } : t)));

  const go = async (asked: string) => {
    if (!asked.trim() || stop.current) return;
    const id = Date.now();
    setTurns((all) => [...all, { id, asked, results: [] }]);
    setText('');
    setBusy('Reading');
    const job = ask<Said>('research', { text: asked, model }, (e) => {
      if (e.say) setBusy(e.say);
      if (e.result) change(id, (t) => ({ results: [...t.results, e.result as Result] }));
    });
    stop.current = job.stop;
    try {
      const said = await job.answer;
      change(id, () => ({ said }));
    } catch (error) {
      change(id, () => ({ problem: (error as Error).message }));
    } finally {
      stop.current = null;
      setBusy('');
      refresh();
    }
  };
  useEffect(() => {
    if (first) {
      onFirst();
      void go(first);
    }
  }, [first]);
  const chosen = settings.models.find((m) => m.id === model)!;
  return (
    <div className="q-research">
      <div className="q-turns">
        {!turns.length && (
          <div className="welcome">
            <h2>What do you want to find out?</h2>
            <p>Simple requests work without any model. Say "its RSI" or "add EMA 50" to go on with the same data.</p>
            <div className="chips">{TRY.map((t) => <button key={t} onClick={() => void go(t)}>{t}</button>)}</div>
          </div>
        )}
        {turns.map((t, k) => (
          <section key={t.id} ref={k === turns.length - 1 ? newest : undefined}>
            <p className="message user">{t.asked}</p>
            {t.results.map((r, i) => <Answer key={i} result={r} onKeep={onKeep} onOpen={onOpen} />)}
            {t.said && t.said.by !== 'rules' && (
              <div className="message assistant q-said">
                <Prose text={t.said.text} />
                {!!t.said.checked?.length && <p className="q-warn">These numbers are in none of the results above, so check them: {t.said.checked.join(', ')}</p>}
                <small>Written by {t.said.by}. The numbers and charts come from QUANT's own calculations.</small>
              </div>
            )}
            {t.problem && (
              <p className="status" role="alert">
                {t.problem} {/Settings/.test(t.problem) && <button className="q-link" onClick={onSettings}>Open Settings</button>}
              </p>
            )}
          </section>
        ))}
        {busy && <p className="hint" role="status">{busy}...</p>}
      </div>
      <form className="q-ask" onSubmit={(e: FormEvent) => { e.preventDefault(); void go(text); }}>
        <div className="q-models" role="group" aria-label="Which model answers">
          {settings.models.map((m) => <button type="button" key={m.id} aria-pressed={m.id === model} title={m.good_for} onClick={() => setModel(m.id)}>{m.name}</button>)}
          <small className="hint">{chosen.connected ? `${chosen.good_for} ${chosen.privacy}` : <>Not connected. <button type="button" className="q-link" onClick={onSettings}>Add a key</button></>}</small>
          <span className="grow" />
          {turns.length > 0 && !busy && <button type="button" className="q-link" onClick={() => { void ask('new_research').answer; setTurns(() => []); }}>New research</button>}
        </div>
        <div className="field">
          <textarea value={text} rows={1} maxLength={4000} aria-label="Question" placeholder="Ask about a share, a strategy or a method" onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void go(text); } }} />
          {busy ? <button type="button" className="pill" onClick={() => stop.current?.()}>Stop</button> : <button className="send pill" disabled={!text.trim()}>Ask</button>}
        </div>
      </form>
    </div>
  );
}
