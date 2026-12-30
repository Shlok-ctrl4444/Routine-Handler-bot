export type Memory = {
  id: string;
  type: string;
  category: string;
  /** How it is stored: "Prefers working at night". */
  content: string;
  /** The same, said to the user: "You prefer working at night". */
  text: string;
  reason: string | null;
  status: 'active' | 'done' | 'forgotten';
  uncertain: boolean;
  past: boolean;
  when: string;
  starts: string | null;
  topics: string[];
  entities: string[];
  /** The user's own sentence it was made from. */
  said: string;
  read_by: 'rules' | 'local' | 'cloud' | 'user';
  version: number;
  created: string;
  changed: string;
};
export type AppoloState = {
  open: boolean;
  problem: string;
  /** The database's name. */
  where: string;
  /** Whether the cloud model may help him understand. */
  cloud: boolean;
  /** Whether there is a key for it. */
  connected: boolean;
  voice: 'bright' | 'low';
  /** How many facts Kronos knows, which can be copied. */
  facts: number;
  memories: Memory[];
};
export type MemoryDetails = {
  id: string;
  links: { id: string; kind: 'related' | 'conflicts' | 'replaces'; text: string }[];
  versions: { content: string; when: string; why: string; changed: string }[];
};
export type MemoryChange = { type: 'memory' } & (
  | { action: 'edit'; id: string; content: string; category: string; starts: string | null; uncertain: boolean }
  | { action: 'forget' | 'restore' | 'erase' | 'done' | 'details'; id: string }
  | { action: 'cloud'; on: 'on' | 'off' }
  | { action: 'voice'; voice: string }
  | { action: 'copy' | 'try' }
);
export type ChangeMemory = (change: MemoryChange) => boolean;
