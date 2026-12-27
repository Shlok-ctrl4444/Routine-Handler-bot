/** The secrets of the reactor lock. It keeps people out of the page on this device. It does not encrypt anything. */

/** How many marks make a code, and digits a PIN. */
export const LENGTH = { code: 3, pin: 4 };
/** Marks are this many degrees apart. */
export const STEP = 30;
const TRIES = 5;
const WAIT_MS = 30_000;
const KEY = 'kronos-lock';

/** The two secrets that open the lock: marks on the reactor, or a PIN. Either one is enough. */
export type Kind = 'code' | 'pin';
type Secret = { salt: string; hash: string };
type Saved = { code?: Secret; pin?: Secret; wrong: number; until: number };

const read = (): Saved => {
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? 'null') ?? { wrong: 0, until: 0 };
  } catch {
    return { wrong: 0, until: 0 };
  }
};
const write = (saved: Saved) => localStorage.setItem(KEY, JSON.stringify(saved));

async function digest(code: number[], salt: string) {
  const key = await crypto.subtle.importKey('raw', new TextEncoder().encode(code.join('-')), 'PBKDF2', false, ['deriveBits']);
  const bits = await crypto.subtle.deriveBits({ name: 'PBKDF2', hash: 'SHA-256', salt: new TextEncoder().encode(salt), iterations: 200_000 }, key, 256);
  return Array.from(new Uint8Array(bits), (b) => b.toString(16).padStart(2, '0')).join('');
}

export const has = (kind: Kind) => !!read()[kind];
/** Whether opening it takes more than a turn. */
export const isSecret = () => has('code') || has('pin');
export function remove(kind: Kind) {
  const { [kind]: _, ...rest } = read();
  write({ ...rest, wrong: 0, until: 0 });
}
export async function save(kind: Kind, entered: number[]) {
  const salt = crypto.randomUUID();
  const hash = await digest(entered, salt);
  write({ ...read(), [kind]: { salt, hash }, wrong: 0, until: 0 });
}

/** Seconds until it may be tried again, or 0. */
export const waiting = () => Math.max(0, Math.ceil((read().until - Date.now()) / 1000));

/** Wrong codes and wrong PINs count together. */
export async function attempt(kind: Kind, entered: number[]) {
  const secret = read()[kind];
  if (!secret || waiting()) return false;
  const right = (await digest(entered, secret.salt)) === secret.hash;
  const saved = read();
  const wrong = right ? 0 : saved.wrong + 1;
  // After five wrong tries, every further one has to wait.
  write({ ...saved, wrong, until: wrong >= TRIES ? Date.now() + WAIT_MS : 0 });
  return right;
}
