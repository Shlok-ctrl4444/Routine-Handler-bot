/** The secret code of the reactor lock: three marks on its scale. It keeps people out of the page on this device. It does not encrypt anything. */

export const MARKS = 3;
/** Marks are this many degrees apart. */
export const STEP = 30;
const TRIES = 5;
const WAIT_MS = 30_000;
const KEY = 'kronos-lock';

type Saved = { salt: string; hash: string; wrong: number; until: number };

const read = (): Saved | null => {
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? 'null');
  } catch {
    return null;
  }
};
const write = (saved: Saved) => localStorage.setItem(KEY, JSON.stringify(saved));

async function digest(code: number[], salt: string) {
  const key = await crypto.subtle.importKey('raw', new TextEncoder().encode(code.join('-')), 'PBKDF2', false, ['deriveBits']);
  const bits = await crypto.subtle.deriveBits({ name: 'PBKDF2', hash: 'SHA-256', salt: new TextEncoder().encode(salt), iterations: 200_000 }, key, 256);
  return Array.from(new Uint8Array(bits), (b) => b.toString(16).padStart(2, '0')).join('');
}

export const hasCode = () => !!read();
export const removeCode = () => localStorage.removeItem(KEY);
export async function saveCode(code: number[]) {
  const salt = crypto.randomUUID();
  write({ salt, hash: await digest(code, salt), wrong: 0, until: 0 });
}

/** Seconds until it may be tried again, or 0. */
export const waiting = () => Math.max(0, Math.ceil(((read()?.until ?? 0) - Date.now()) / 1000));

export async function tryCode(code: number[]) {
  const saved = read();
  if (!saved) return true;
  if (waiting()) return false;
  const right = (await digest(code, saved.salt)) === saved.hash;
  const wrong = right ? 0 : saved.wrong + 1;
  // After five wrong tries, every further one has to wait.
  write({ ...saved, wrong, until: wrong >= TRIES ? Date.now() + WAIT_MS : 0 });
  return right;
}
