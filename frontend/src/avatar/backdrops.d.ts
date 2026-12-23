declare module '*/backdrops.js' {
  import type * as Three from 'three';
  export type Look = { label: string; floor: number; floorPower: number; rim: number; rimPower: number; key: number; keyPower: number; page: string };
  export const LOOKS: Record<string, Look>;
  export function backdropTexture(three: typeof Three, name: string): Three.CanvasTexture;
  export function fitBackdrop(texture: Three.Texture, aspect: number): void;
  export function makeFloor(three: typeof Three): Three.Mesh;
  export function setFloor(floor: Three.Mesh, look: Look): void;
}
