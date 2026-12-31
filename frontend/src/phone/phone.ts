import { useSyncExternalStore } from 'react';

/** What the Android app offers its pages. See android/app/src/main/java/app/kronos/Page.kt. */
type Native = {
  /** The page can take messages now. */
  ready(): void;
  post(text: string): void;
  listen(): void;
  stopListening(): void;
  playing(on: boolean): void;
  state(): string;
  set(name: string, on: boolean): void;
  torch(on: boolean): void;
  ask(what: 'microphone' | 'overlay' | 'notifications' | 'battery' | 'import' | 'teach' | 'forget' | 'teach_appolo' | 'forget_appolo' | 'voice' | 'contacts' | 'unlock' | 'character'): void;
  /** Asks where to put a text file, and writes it. */
  save(name: string, text: string): void;
  openApp(): void;
  close(): void;
};

export type PhoneState = {
  /** Whether it listens for "Hey Kronos" in the background, and for "Hey Appolo". */
  wake: boolean;
  wakeAppolo: boolean;
  locked: boolean;
  aloud: boolean;
  /** What the user has allowed. */
  microphone: boolean;
  overlay: boolean;
  notifications: boolean;
  battery: boolean;
  contacts: boolean;
  /** Whether the light is on. Missing on a phone without one. */
  torch?: boolean;
  /** The phone has a screen lock of its own, which can open the reactor too. */
  secure: boolean;
  /** How many recordings of the user's own "Hey Kronos" it knows. */
  taught: number;
  taughtAppolo: number;
  /** Progress or a result to show, such as "Say it again (2 of 3)". */
  note: string;
};
export type Ears = { state: 'off' | 'waiting' | 'listening' | 'understanding' | 'silence'; heard: string };

declare global {
  interface Window {
    KronosPhone?: Native;
    fromKronos?: (kind: 'message' | 'sound' | 'ears' | 'phone' | 'unlocked', value: string) => void;
  }
}

/** Set only inside the Android app. */
export const phone = window.KronosPhone;
export const isPopup = !!phone && new URLSearchParams(location.search).has('popup');

/** Who was called by name, for the pop-up. */
export const calledFor = isPopup && new URLSearchParams(location.search).get('who') === 'appolo' ? 'appolo' : 'kronos';

/** The 3D character crashed the page before, so do without him. */
export const isPlain = !!phone && new URLSearchParams(location.search).has('plain');

let ears: Ears = { state: 'off', heard: '' };
let state: PhoneState | null = phone ? JSON.parse(phone.state()) : null;
let link: PhoneSocket | null = null;
/** Messages that aren't the chat's: answers of the skills, and what the app wants of QUANT's worker. */
const others: { skills?: (message: unknown) => void; quant?: (message: unknown) => void } = {};
export const listenFor = <T>(kind: keyof typeof others, take: ((message: T) => void) | undefined) => void (others[kind] = take as (message: unknown) => void);
const unlockers = new Set<() => void>();
const watchers = new Set<() => void>();
const watch = (watcher: () => void) => {
  watchers.add(watcher);
  return () => watchers.delete(watcher);
};

/** Stands in for the WebSocket: the assistant runs inside the app, so there is no connection to lose. */
export class PhoneSocket {
  readyState: number = WebSocket.OPEN;
  binaryType = 'arraybuffer';
  onmessage: ((event: { data: string | ArrayBuffer }) => void) | null = null;
  onclose: (() => void) | null = null;

  constructor() {
    link = this;
    queueMicrotask(() => link === this && phone!.ready());
  }

  send(message: string | ArrayBuffer) {
    if (typeof message === 'string') phone!.post(message);
  }

  close() {
    this.readyState = WebSocket.CLOSED;
    if (link === this) link = null;
  }
}

if (phone) {
  window.fromKronos = (kind, value) => {
    if (kind === 'message') {
      const other = value.startsWith('{"skills":') ? 'skills' : value.startsWith('{"quant":') ? 'quant' : null;
      if (other) others[other]?.(JSON.parse(value)[other]);
      else link?.onmessage?.({ data: value });
    }
    else if (kind === 'sound') link?.onmessage?.({ data: Uint8Array.from(atob(value), (c) => c.charCodeAt(0)).buffer });
    else if (kind === 'unlocked') for (const unlock of unlockers) unlock();
    else {
      if (kind === 'ears') ears = JSON.parse(value);
      else state = JSON.parse(value);
      for (const watcher of watchers) watcher();
    }
  };
}

/** Calls back when the user has passed the phone's own screen lock. */
export function onUnlocked(open: () => void) {
  unlockers.add(open);
  return () => void unlockers.delete(open);
}

export const useEars = () => useSyncExternalStore(watch, () => ears);
export const usePhone = () => useSyncExternalStore(watch, () => state);
