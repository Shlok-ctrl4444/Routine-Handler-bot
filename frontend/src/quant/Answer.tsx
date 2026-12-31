import { phone } from '../phone/phone';
import { useState } from 'react';
import { Plot } from './Plot';
import type { As, Block, Result } from './types';

export function show(value: number | string | boolean | null, as: As = ''): string {
  if (value === null || value === undefined) return '–';
  if (typeof value !== 'number') return typeof value === 'boolean' ? (value ? 'yes' : 'no') : value;
  const digits = (n: number) => value.toLocaleString('en-IN', { minimumFractionDigits: n, maximumFractionDigits: n });
  switch (as) {
    case 'percent':
      return `${(100 * value).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}%`;
    case 'whole':
      return digits(0);
    case 'p':
      return value < 0.001 ? '< 0.001' : value.toFixed(3);
    case 'times':
      return `${value.toFixed(1)}×`;
    default:
      return Number.isInteger(value) && Math.abs(value) < 1e6 ? String(value) : Math.abs(value) >= 1e5 ? digits(0) : digits(Math.abs(value) >= 1 ? 2 : Math.abs(value) >= 0.1 ? 3 : 4);
  }
}

const BASIS = {
  observed: 'Observed data',
  estimated: 'Estimate from a model',
  simulated: 'Simulation',
  hypothetical: 'Hypothetical',
  reference: 'Reference',
};

function Table({ title, columns, rows }: Extract<Block, { kind: 'table' }>) {
  const [all, setAll] = useState(false);
  // In some tables each row has a format of its own, which is in the last column.
  const numeric = columns.map((_, i) => rows.some((r) => typeof r[i] === 'number'));
  const own = columns.some((c) => c.as === 'row') ? columns.length - 1 : -1;
  const heads = own < 0 ? columns : columns.slice(0, own);
  const some = all ? rows : rows.slice(0, 15);
  const save = () => {
    const cell = (v: unknown) => (typeof v === 'string' && /[",\n]/.test(v) ? `"${v.replaceAll('"', '""')}"` : String(v ?? ''));
    const text = [heads.map((c) => cell(c.name)), ...rows.map((r) => r.slice(0, heads.length).map(cell))].map((r) => r.join(',')).join('\n');
    const name = `${title.replace(/[^\w.-]+/g, '-')}.csv`;
    if (phone) return phone.save(name, text);
    const link = Object.assign(document.createElement('a'), { href: URL.createObjectURL(new Blob([text], { type: 'text/csv' })), download: name });
    link.click();
    URL.revokeObjectURL(link.href);
  };
  return (
    <section className="q-table">
      <header>
        <h4>{title}</h4>
        <button className="q-link" onClick={save}>Save as CSV</button>
      </header>
      <div>
        <table>
          <thead>
            <tr>{heads.map((c, i) => <th key={i} className={numeric[i] ? 'n' : undefined}>{c.name}</th>)}</tr>
          </thead>
          <tbody>
            {some.map((r, k) => (
              <tr key={k}>{heads.map((c, i) => <td key={i} className={numeric[i] ? 'n' : undefined}>{show(r[i], c.as === 'row' ? (r[own] as As) : c.as)}</td>)}</tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length > 15 && <button className="q-link" onClick={() => setAll(!all)}>{all ? 'Show fewer' : `Show all ${rows.length} rows`}</button>}
    </section>
  );
}

function Part(block: Block) {
  switch (block.kind) {
    case 'chart':
      return <Plot figure={block.figure} name={block.name} />;
    case 'table':
      return <Table {...block} />;
    case 'text':
      return <p>{block.text}</p>;
    case 'numbers':
      return (
        <dl className="q-numbers">
          {block.items.map((n, i) => (
            <div key={i}>
              <dt>{n.label}</dt>
              <dd>{show(n.value, n.as)}</dd>
            </div>
          ))}
        </dl>
      );
    case 'notes':
      return (
        <div className="q-notes">
          {block.notes.map((n) => (
            <section key={n.title}>
              <h4>{n.title} <span className={`q-tag ${n.status}`}>{n.status === 'established' ? 'Established' : 'Debated'}</span></h4>
              <p>{n.text}</p>
              {n.formula && <code>{n.formula}</code>}
              <p className="hint">{n.pitfall}</p>
            </section>
          ))}
        </div>
      );
  }
}

type Props = { result: Result; onKeep?: (id: number) => void; onOpen?: (result: Result) => void };

/** One result: what it says, what it is, the charts and tables, and where every number comes from. */
export function Answer({ result: r, onKeep, onOpen }: Props) {
  const [kept, setKept] = useState(!!r.kept);
  return (
    <article className="q-answer">
      <header>
        <h3>{r.title}</h3>
        <span className={`q-tag ${r.basis}`}>{BASIS[r.basis]}</span>
        <span className="grow" />
        {onOpen && <button className="q-link" onClick={() => onOpen(r)}>Change settings</button>}
        {r.experiment && onKeep && (
          <button className="q-link" disabled={kept} onClick={() => { onKeep(r.experiment!); setKept(true); }}>{kept ? 'Kept' : 'Keep'}</button>
        )}
      </header>
      {r.summary && <p>{r.summary}</p>}
      {r.blocks.map((b, i) => <Part key={i} {...b} />)}
      {(r.notes.length > 0 || r.data.length > 0) && (
        <details open={r.notes.length > 0 && r.notes.length < 4}>
          <summary>Data and assumptions</summary>
          <ul>
            {r.notes.map((n) => <li key={n}>{n}</li>)}
            {r.data.map((d) => (
              <li key={d.id}>
                {d.symbol}, {d.exchange}: {d.rows.toLocaleString('en-IN')} {d.timeframe} bars from {d.first.slice(0, 10)} to {d.last.slice(0, 10)}, adjusted for {d.adjustment}, quality {d.grade}. {d.source}, fetched {new Date(d.fetched).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })}. Fingerprint {d.version}.
              </li>
            ))}
            {(r.experiment || r.versions) && (
              <li>
                {r.experiment && `Run ${r.experiment}`}{r.at && ` of ${new Date(r.at).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })}`}{r.seconds !== undefined && `, worked out in ${r.seconds} s`}
                {r.versions && `, with ${Object.entries(r.versions).map(([k, v]) => `${k} ${v}`).join(', ')}`}.
              </li>
            )}
          </ul>
        </details>
      )}
    </article>
  );
}
