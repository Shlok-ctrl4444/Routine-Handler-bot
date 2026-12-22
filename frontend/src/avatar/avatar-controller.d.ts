declare module '*/avatar-controller.js' {
  import type { Object3D } from 'three';
  export class AvatarController {
    constructor(root: Object3D);
    level: number;
    connect(context: AudioContext, node: AudioNode): void;
    disconnect(): void;
    setState(state: 'idle' | 'listening' | 'thinking'): void;
    update(seconds: number): void;
  }
}
