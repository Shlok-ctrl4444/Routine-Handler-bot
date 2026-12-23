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
  ask(what: 'microphone' | 'overlay' | 'notifications' | 'battery' | 'import' | 'teach' | 'forget' | 'voice' | 'contacts'): void;
  openApp(): void;
  close(): void;
};

export type PhoneState = {
  wake: boolean;
  locked: boolean;
  aloud: boolean;
  /** What the user has allowed. */
  microphone: boolean;
  overlay: boolean;
  notifications: boolean;
  battery: boolean;
  contacts: boolean;
  /** How many recordings of the user's own "Hey Kronos" it knows. */
  taught: number;
  /** Progress or a result to show, such as "Say it again (2 of 3)". */
  note: string;
};
export type Ears = { state: 'off' | 'waiting' | 'listening' | 'understanding' | 'silence'; heard: string };

declare global {
  interface Window {
    KronosPhone?: Native;
    fromKronos?: (kind: 'message' | 'sound' | 'ears' | 'phone', value: string) => void;
  }
}

/** Set only inside the Android app. */
export const phone = window.KronosPhone;
export const isPopup = !!phone && new URLSearchParams(location.search).has('popup');

/** The 3D character crashed the page before, so do without him. */
export const isPlain = !!phone && new URLSearchParams(location.search).has('plain');

let ears: Ears = { state: 'off', heard: '' };
let state: PhoneState | null = phone ? JSON.parse(phone.state()) : null;
let link: PhoneSocket | null = null;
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
    if (kind === 'message') link?.onmessage?.({ data: value });
    else if (kind === 'sound') link?.onmessage?.({ data: Uint8Array.from(atob(value), (c) => c.charCodeAt(0)).buffer });
    else {
      if (kind === 'ears') ears = JSON.parse(value);
      else state = JSON.parse(value);
      for (const watcher of watchers) watcher();
    }
  };
}

export const useEars = () => useSyncExternalStore(watch, () => ears);
export const usePhone = () => useSyncExternalStore(watch, () => state);
