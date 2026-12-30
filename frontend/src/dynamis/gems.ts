/** Which finger holds which skill. The skills themselves come from the backend (backend/skills/registry.py); this is how each stone looks. */
export const FINGERS = ['thumb', 'index', 'middle', 'ring', 'little'] as const;
export type Finger = (typeof FINGERS)[number];

export const STONES: Record<Finger, { stone: string; finger: string; color: string; deep: string }> = {
  thumb: { stone: 'Amber', finger: 'Thumb', color: '#ffa51f', deep: '#b34700' },
  index: { stone: 'Electric cyan', finger: 'Index finger', color: '#22d9ff', deep: '#0092dd' },
  middle: { stone: 'Emerald', finger: 'Middle finger', color: '#1fe57c', deep: '#00703a' },
  ring: { stone: 'Ruby', finger: 'Ring finger', color: '#ff2b45', deep: '#8f0016' },
  little: { stone: 'Violet', finger: 'Little finger', color: '#ab5cff', deep: '#4a12b0' },
};

/** What the backend says about the skill behind a stone. */
export type Gem = {
  finger: Finger;
  /** Missing while no skill is assigned. */
  skill?: { id: string; name: string; about: string };
  /** Whether it can be opened on this device, and why not. */
  ready: boolean;
  why: string;
};
