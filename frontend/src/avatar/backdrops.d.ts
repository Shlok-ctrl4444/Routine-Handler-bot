declare module '*/backdrops.js' {
  import type * as Three from 'three';
  export type Look = { label: string; rim: number; rimPower: number; key: number; keyPower: number; stone: number; page: string };
  export const LOOKS: Record<string, Look>;
  export function backdropTexture(three: typeof Three, name: string): Three.Texture;
  export function fitBackdrop(texture: Three.Texture, aspect: number): void;
  export function makePedestal(three: typeof Three): Three.Group;
  export function setPedestal(pedestal: Three.Group, look: Look): void;
}
