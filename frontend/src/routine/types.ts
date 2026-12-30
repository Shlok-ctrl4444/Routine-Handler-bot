export type Item = { id: number | null; activity: string; days: string; start: string; end: string | null; remind: number };
export type Settings = { name: string; morning: string; evening: string };
export type Task = { id: number; text: string; day: string | null; time: string | null; end: string | null; remind: number };

export type CalendarEvent = { key: string; title: string; start: string; end: string; all_day: number };
export type CalendarState = {
  connected: boolean;
  /** When it was last read, as local time. */
  updated: string;
  remind: string;
  problem: string;
  /** Today and the next 7 days. */
  events: CalendarEvent[];
};
export type CalendarChange = { type: 'calendar' } & (
  | { action: 'connect'; address: string }
  | { action: 'remind'; minutes: string }
  | { action: 'refresh' | 'disconnect' }
);

export type CloudState = {
  name: string;
  connected: boolean;
  on: boolean;
  shares: boolean;
  /** Answers left today, once the provider has said so. */
  left: number | null;
  problem: string;
};
export type CloudChange = { type: 'cloud' } & (
  | { action: 'connect'; key: string }
  | { action: 'turn'; on?: 'on' | 'off'; shares?: 'on' | 'off' }
  | { action: 'forget' }
);

/** Sarvam's Indian English voice. */
export type VoiceState = {
  name: string;
  connected: boolean;
  on: boolean;
  voice: string;
  /** Ids and what to call them. */
  voices: Record<string, string>;
  /** Rupees of credit used from here. */
  spent: number;
  problem: string;
};
export type VoiceChange = { type: 'sarvam' } & (
  | { action: 'connect'; key: string }
  | { action: 'turn'; on?: 'on' | 'off'; voice?: string }
  | { action: 'try' | 'forget' }
);

export type RoutineState = {
  /** Missing when speech is not turned on. */
  sarvam: VoiceState | null;
  cloud: CloudState;
  /** Whether it remembers things the user mentions in passing. */
  notices: boolean;
  /** False when APPOLO keeps the memories. Then only what was saved before is here. */
  keeps: boolean;
  calendar: CalendarState;
  items: Item[];
  /** A changed table waiting for the user's yes. */
  draft: Item[] | null;
  tasks: Task[];
  settings: Settings;
  facts: { id: number; text: string; noticed: string | null }[];
  today: string;
  /** Ids of today's finished activities. */
  done: number[];
};

export type RoutineChange = { type: 'routine' } & (
  | { action: 'save'; items: Item[] }
  | ({ action: 'settings'; notices?: 'on' | 'off' } & Partial<Settings>)
  | { action: 'discard' }
  | { action: 'mark'; id: number; done: boolean }
  | { action: 'add_task'; text: string; day: string | null }
  | { action: 'finish_task' | 'delete_task' | 'delete_fact'; id: number }
);
export type Change = (change: RoutineChange | CalendarChange | CloudChange | VoiceChange) => boolean;

export const DAY_NAMES = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];

export const sayTime = (clock: string) => {
  const [hour, minute] = clock.split(':').map(Number);
  return `${hour % 12 || 12}${minute ? `:${String(minute).padStart(2, '0')}` : ''} ${hour < 12 ? 'AM' : 'PM'}`;
};
export const sayTimes = (item: Item) => sayTime(item.start) + (item.end ? ` to ${sayTime(item.end)}` : '');
export const sayDays = (days: string) =>
  ({ '0123456': 'Every day', '01234': 'Weekdays', '56': 'Weekends' })[days] ??
  [...days].map((d) => DAY_NAMES[Number(d)].slice(0, 3)).join(', ');

/** Dates arrive as 2026-12-22. Read them as local days, not UTC. */
const localDay = (iso: string) => new Date(`${iso}T00:00`);
export const weekday = (iso: string) => String((localDay(iso).getDay() + 6) % 7);
export const sayDate = (iso: string) =>
  localDay(iso).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' });
