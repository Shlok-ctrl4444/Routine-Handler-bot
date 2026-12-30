import { useState } from 'react';
import type { Catalog, Dataset, Param, Strategy } from './types';

export const nameOf = (d: Dataset) => `${d.symbol}, ${d.timeframe}${d.adjustment === 'splits and dividends' ? '' : d.adjustment === 'splits only' ? ', without dividends' : ', own file'}`;

type Props = { param: Param; value: unknown; onChange: (value: unknown) => void; datasets: Dataset[]; catalog: Catalog; strategies: Record<string, Strategy> };

function Many({ value, onChange, datasets, help }: { value: string[]; onChange: (v: string[]) => void; datasets: Dataset[]; help: string }) {
  const [more, setMore] = useState('');
  const add = () => {
    const names = more.split(',').map((s) => s.trim()).filter(Boolean);
    if (names.length) onChange([...new Set([...value, ...names])]);
    setMore('');
  };
  const known = new Map(datasets.map((d) => [d.id, d]));
  return (
    <div className="q-many">
      {[...datasets.map((d) => d.id), ...value.filter((v) => !known.has(v))].map((id) => (
        <button type="button" key={id} aria-pressed={value.includes(id)} onClick={() => onChange(value.includes(id) ? value.filter((v) => v !== id) : [...value, id])}>
          {known.has(id) ? nameOf(known.get(id)!) : id}
        </button>
      ))}
      <input value={more} placeholder={help || 'Add a symbol'} aria-label="Add a symbol" onChange={(e) => setMore(e.target.value)} onBlur={add} onKeyDown={(e) => { if (e.key === 'Enter' && more.trim()) { e.preventDefault(); add(); } }} />
    </div>
  );
}

function One({ value, onChange, datasets, help }: { value: string; onChange: (v: string) => void; datasets: Dataset[]; help: string }) {
  const known = datasets.some((d) => d.id === value);
  const [other, setOther] = useState(!known && (!!value || !datasets.length));
  return (
    <div className="q-one">
      {datasets.length > 0 && (
        <select value={other ? '' : value} onChange={(e) => { setOther(!e.target.value); onChange(e.target.value); }}>
          {datasets.map((d) => <option key={d.id} value={d.id}>{nameOf(d)}</option>)}
          <option value="">Another symbol...</option>
        </select>
      )}
      {other && <input value={value} placeholder={help} aria-label="Symbol" onChange={(e) => onChange(e.target.value)} />}
    </div>
  );
}

/** "fast: 10, 20" or "RELIANCE: 60" on lines, as an object. Lists only where a setting has several values to try. */
export function readPairs(text: string, lists: boolean): Record<string, number | number[]> {
  const out: Record<string, number | number[]> = {};
  for (const m of text.matchAll(/([A-Za-z^_&][\w.&^-]*)\s*[:=]\s*((?:-?[\d.]+[ ,;]*)+)/g)) {
    const numbers = (m[2].match(/-?[\d.]+/g) ?? []).map(Number).filter(Number.isFinite);
    out[m[1]] = lists ? numbers : numbers[0];
  }
  return out;
}
export const writePairs = (value: unknown) => (typeof value === 'string' ? value : Object.entries((value ?? {}) as object).map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(', ') : v}`).join('\n'));

const RULES = [
  ['long_entry', 'Buy when', 'close > ema(50) and rvol(20) > 1.5'],
  ['long_exit', 'Sell when', 'close < ema(20)'],
  ['short_entry', 'Go short when', ''],
  ['short_exit', 'Cover when', ''],
] as const;
const MONEY = [
  ['capital', 'Capital'], ['stop_percent', 'Stop, %'], ['target_percent', 'Target, %'], ['trail_percent', 'Trailing stop, %'], ['max_bars', 'Longest holding, bars'],
  ['cost_bps', 'Costs, bps an order'], ['cost_fixed', 'Fixed cost an order'], ['slippage_bps', 'Slippage, bps'], ['borrow_percent', 'Borrowing shares, % a year'], ['max_positions', 'Most positions'],
] as const;
export const EXAMPLES: Record<string, Strategy> = {
  'Breakout on high volume': { long_entry: 'close > highest(shift(high, 1), window) and rvol(20) > surge', long_exit: 'close < ema(trend)', params: { window: 20, surge: 1.5, trend: 20 }, stop_percent: 8 },
  'Moving average crossover': { long_entry: 'crosses_above(ema(fast), ema(slow))', long_exit: 'crosses_below(ema(fast), ema(slow))', params: { fast: 20, slow: 50 } },
  'RSI pullback in an uptrend': { long_entry: 'close > sma(200) and rsi(n) < low', long_exit: 'rsi(n) > high', params: { n: 5, low: 30, high: 65 }, max_bars: 20 },
  'Weekly trend, daily entry': { long_entry: 'higher("week", close > ema(10)) and crosses_above(close, sma(n))', long_exit: 'close < sma(n)', params: { n: 20 }, stop_percent: 6 },
};

export function StrategyFields({ value, onChange, catalog, strategies }: { value: Strategy; onChange: (v: Strategy) => void; catalog: Catalog; strategies: Record<string, Strategy> }) {
  const [params, setParams] = useState(() => writePairs(value.params));
  const set = (name: string, v: unknown) => onChange({ ...value, [name]: v });
  const number = (name: string) => (value[name] ?? catalog.strategy[name]) as number | string;
  const pick = (name: string) => {
    const spec = strategies[name] ?? EXAMPLES[name];
    if (!spec) return;
    setParams(writePairs(spec.params));
    onChange(spec);
  };
  return (
    <fieldset className="q-strategy">
      <label className="q-field">
        <span>Start from</span>
        <select value="" onChange={(e) => pick(e.target.value)}>
          <option value="">Choose...</option>
          {Object.keys(strategies).length > 0 && <optgroup label="Saved">{Object.keys(strategies).map((n) => <option key={n}>{n}</option>)}</optgroup>}
          <optgroup label="Examples to test, not advice">{Object.keys(EXAMPLES).map((n) => <option key={n}>{n}</option>)}</optgroup>
        </select>
      </label>
      {RULES.map(([name, label, help]) => (
        <label key={name} className="q-field wide">
          <span>{label}</span>
          <input className="mono" spellCheck={false} value={(value[name] as string) ?? ''} placeholder={help} onChange={(e) => set(name, e.target.value)} />
        </label>
      ))}
      <label className="q-field wide">
        <span>Settings in the rules</span>
        <textarea className="mono" rows={3} value={params} placeholder="fast: 20" onChange={(e) => { setParams(e.target.value); set('params', readPairs(e.target.value, false)); }} />
      </label>
      <details>
        <summary>Size, exits and costs</summary>
        <div className="q-grid">
          <label className="q-field">
            <span>Size of a position</span>
            <select value={String(number('sizing'))} onChange={(e) => set('sizing', e.target.value)}>{Object.entries(catalog.sizing).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
          </label>
          {([['size', 'Size'], ...MONEY] as const).map(([name, label]) => (
            <label key={name} className="q-field">
              <span>{label}</span>
              <input type="number" step="any" value={number(name)} onChange={(e) => set(name, e.target.value === '' ? undefined : Number(e.target.value))} />
            </label>
          ))}
        </div>
      </details>
      <details>
        <summary>What can be in a rule</summary>
        <p className="hint">{catalog.help} Write shift(close, 5) for the close five bars ago and higher("week", ema(10)) for a longer timeframe. Rules see only finished bars.</p>
      </details>
    </fieldset>
  );
}

/** One setting of a tool. */
export function Field({ param: p, value, onChange, datasets, catalog, strategies }: Props) {
  const label = <span>{p.label}</span>;
  switch (p.kind) {
    case 'strategy':
      return <StrategyFields value={(value ?? {}) as Strategy} onChange={onChange} catalog={catalog} strategies={strategies} />;
    case 'dataset':
      return <div className="q-field wide">{label}<One value={(value as string) ?? ''} onChange={onChange} datasets={datasets} help="RELIANCE" /></div>;
    case 'datasets':
      return <div className="q-field wide">{label}<Many value={(value as string[]) ?? []} onChange={onChange} datasets={p.name === 'symbols' ? [] : datasets} help={p.name === 'symbols' ? p.help : 'Add a symbol'} /></div>;
    case 'bool':
      return <label className="q-check"><input type="checkbox" checked={!!value} onChange={(e) => onChange(e.target.checked)} />{p.label}</label>;
    case 'choice':
      return <label className="q-field">{label}<select value={String(value)} onChange={(e) => onChange(e.target.value)}>{p.choices.map((c) => <option key={c}>{c}</option>)}</select></label>;
    case 'params':
      return <label className="q-field wide">{label}<textarea className="mono" rows={2} value={writePairs(value)} placeholder={p.help} onChange={(e) => onChange(e.target.value)} /></label>;
    case 'long':
      if (p.name === 'csv') return <label className="q-field wide">{label}<input type="file" accept=".csv,text/csv" onChange={async (e) => onChange(await e.target.files?.[0]?.text())} /></label>;
      return <label className="q-field wide">{label}<textarea className="mono" rows={4} spellCheck={false} value={(value as string) ?? ''} onChange={(e) => onChange(e.target.value)} />{p.help && <small>{p.help}</small>}</label>;
    case 'number':
    case 'whole':
      return <label className="q-field">{label}<input type="number" step={p.kind === 'whole' ? 1 : 'any'} min={p.choices[0]} max={p.choices[1]} value={(value as number) ?? ''} placeholder={p.must ? '' : 'Automatic'} onChange={(e) => onChange(e.target.value === '' ? null : Number(e.target.value))} /></label>;
    case 'date':
      return <label className="q-field">{label}<input type="date" value={(value as string) ?? ''} onChange={(e) => onChange(e.target.value)} /></label>;
    default: {
      const names = p.name === 'indicators';
      return (
        <div className="q-field wide">
          <label className="q-field">
            {label}
            <input className={p.kind === 'formula' || names ? 'mono' : undefined} spellCheck={false} value={(value as string) ?? ''} placeholder={p.help} onChange={(e) => onChange(e.target.value)} />
          </label>
          {names && (
            <span className="q-many small">
              {catalog.indicators.map((i) => (
                <button type="button" key={i.name} title={i.title} onClick={() => onChange([value, [i.name, ...Object.values(i.settings).filter(Boolean)].join(' ')].filter(Boolean).join(', '))}>{i.name}</button>
              ))}
            </span>
          )}
        </div>
      );
    }
  }
}
