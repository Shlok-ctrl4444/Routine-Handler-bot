export type Kind = 'dataset' | 'datasets' | 'text' | 'long' | 'formula' | 'number' | 'whole' | 'choice' | 'date' | 'bool' | 'params' | 'strategy';
export type Param = { name: string; kind: Kind; label: string; default: unknown; choices: (string | number)[]; help: string; must: boolean };
export type Tool = { do: string; section: string; title: string; about: string; params: Param[] };
export type Dataset = {
  id: string; symbol: string; name: string; exchange: string; provider: string; timeframe: string; adjustment: string; currency: string;
  first: string; last: string; rows: number; fetched: string; version: string; source: string; grade: 'good' | 'fair' | 'poor'; problems: string[];
};
export type Strategy = Record<string, unknown> & { params?: Record<string, number> };
export type As = '' | 'percent' | 'number' | 'whole' | 'money' | 'p' | 'times' | 'row';
export type Figure = { data: Record<string, unknown>[]; layout: Record<string, unknown> };
export type Block =
  | { kind: 'chart'; name: string; figure: Figure }
  | { kind: 'numbers'; items: { label: string; value: number | string | null; as: As }[] }
  | { kind: 'table'; title: string; columns: { name: string; as: As }[]; rows: (number | string | boolean | null)[][] }
  | { kind: 'text'; text: string }
  | { kind: 'notes'; notes: { title: string; field: string; status: 'established' | 'debated'; text: string; formula: string; pitfall: string }[] };
export type Result = {
  do: string; args: Record<string, unknown>; title: string; summary: string; basis: 'observed' | 'estimated' | 'simulated' | 'hypothetical' | 'reference';
  blocks: Block[]; notes: string[]; data: Dataset[]; seconds?: number; experiment?: number; kept?: boolean; at?: string; versions?: Record<string, string>;
};
export type Experiment = { id: number; at: string; name: string; do: string; data: Dataset[]; kept: boolean };
export type About = { datasets: Dataset[]; experiments: Experiment[]; strategies: Record<string, Strategy>; now: { datasets: string[]; strategy: Strategy | null } };
export type Catalog = {
  tools: Tool[]; indicators: { name: string; title: string; settings: Record<string, number> }[]; functions: string[]; series: string[]; help: string;
  sizing: Record<string, string>; strategy: Strategy; versions: Record<string, string>;
};
export type ModelState = { id: string; name: string; provider: string; good_for: string; privacy: string; key_page: string; needs_account: boolean; connected: boolean };
export type Settings = { models: ModelState[]; tokens: Record<string, boolean>; problem: string };
export type Said = { text: string; by: string; checked?: string[] };
/** Asks QUANT and reports how far it is. */
export type Ask = <T>(what: string, args?: object, event?: (e: { say?: string; result?: unknown }) => void) => { answer: Promise<T>; stop: () => void };
