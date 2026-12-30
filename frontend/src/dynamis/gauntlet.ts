import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import full from '../../../avatar/dynamis.glb?url';
import small from '../../../avatar/dynamis-small.glb?url';
import { Scan } from '../avatar/arrival';
import { FINGERS, STONES, type Finger } from './gems';

/** How far each joint bends towards the palm, in radians, from the knuckle to the tip. */
const REST: Record<Finger, [number, number, number]> = {
  thumb: [0, 0.16, 0.24],
  index: [0.1, 0.3, 0.2],
  middle: [0.17, 0.4, 0.24],
  ring: [0.24, 0.48, 0.28],
  little: [0.3, 0.52, 0.3],
};
/** The chosen finger stretches, and the others give way. */
const CHOSEN = [-0.1, 0.06, 0.05];
const GIVE_WAY = [0.07, 0.13, 0.07];
const SIZE = 0.345;
/** Beside Kronos, a little in front of him. */
const PLACE = new THREE.Vector3(0.125, 0.217, 0.14);

const LIGHT_VERTEX = 'varying vec2 vAt; void main() { vAt = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }';
/** A channel: uv.x is 0 at the stone and 1 at the heart. */
const CHANNEL = /* glsl */ `
  uniform vec3 color; uniform float time, on, dim, shown; varying vec2 vAt;
  void main() {
    float across = 1.0 - abs(vAt.y - 0.5) * 2.0;
    float slow = exp(-14.0 * fract(vAt.x - time * 0.22));
    float fast = pow(0.5 + 0.5 * sin((vAt.x * 3.0 - time * 1.9) * 6.2832), 3.0);
    float head = smoothstep(on * 1.35 - 0.35, on * 1.35 - 0.05, vAt.x); // it fills from the stone to the heart
    float full = on * (1.0 - head);
    float light = (0.16 + 0.5 * slow) * dim + full * (0.75 + 1.5 * fast);
    gl_FragColor = vec4((color * light + vec3(0.55) * full * fast * across) * (0.45 + 0.55 * across) * shown, 1.0);
  }`;
const HEART = /* glsl */ `
  uniform vec3 color; uniform float time, on, shown; varying vec2 vAt;
  void main() {
    vec2 p = (vAt - 0.5) * 2.0; float r = length(p), a = atan(p.y, p.x);
    float rings = 0.5 + 0.5 * sin(r * 26.0 - time * (1.6 + 5.0 * on));
    float rays = 0.5 + 0.5 * sin(a * 12.0 + time * 0.6);
    float light = 0.42 + 0.9 * exp(-r * r * 5.0) + 0.16 * rings + 0.1 * rays * r + 0.1 * sin(time * 1.4);
    gl_FragColor = vec4((color * light * (0.75 + 0.85 * on) + vec3(0.9) * exp(-r * r * 14.0) * (0.4 + 0.6 * on)) * shown, 1.0);
  }`;

type Stone = { finger: Finger; mesh: THREE.Mesh; material: THREE.MeshStandardMaterial; on: number; dim: number; joints: { node: THREE.Object3D; rest: THREE.Quaternion; bend: number }[]; light: { on: { value: number }; dim: { value: number } } };

/** Dynamis, the gauntlet: five stones, a bending hand and the light that runs from a stone to the heart. */
export class Gauntlet {
  readonly root = new THREE.Group();
  /** Which stone is awake. */
  chosen: Finger | null = null;
  /** Which stone the pointer is over. */
  near: Finger | null = null;
  /** 0 when it is away, 1 when it is here. */
  presence = 0;
  private readonly stones: Stone[] = [];
  private readonly time = { value: 0 };
  private readonly shown = { value: 0 };
  private readonly heart = { color: { value: new THREE.Color(STONES.index.color) }, on: { value: 0 } };
  private readonly made: { dispose(): void }[] = [];
  private readonly scan: Scan;

  static async load(phone: boolean) {
    return new Gauntlet((await new GLTFLoader().loadAsync(phone ? small : full)).scene);
  }

  private constructor(model: THREE.Object3D) {
    this.root.name = 'DYNAMIS';
    this.root.add(model);
    this.root.position.copy(PLACE);
    this.root.visible = false;
    model.scale.setScalar(SIZE);
    this.scan = new Scan(model);
    const lamp = (fragmentShader: string, own: Record<string, THREE.IUniform>) => {
      const material = new THREE.ShaderMaterial({ uniforms: { time: this.time, shown: this.shown, ...own }, vertexShader: LIGHT_VERTEX, fragmentShader });
      this.made.push(material);
      return material;
    };
    const swap = (name: string, material: THREE.Material) => {
      const mesh = model.getObjectByName(name) as THREE.Mesh | undefined;
      if (!mesh) return;
      (mesh.material as THREE.Material).dispose();
      mesh.material = material;
    };
    const heart = lamp(HEART, this.heart);
    swap('core', heart);
    swap('core_palm', heart);
    const seam = new THREE.MeshBasicMaterial({ color: 0x1a7f9c });
    this.made.push(seam);
    swap('seam', seam);
    for (const finger of FINGERS) {
      const { color, deep } = STONES[finger];
      const light = { on: { value: 0 }, dim: { value: 1 } };
      const channel = lamp(CHANNEL, { color: { value: new THREE.Color(color) }, ...light });
      for (const part of ['a', 'b', 'c']) swap(`flow_${finger}_${part}`, channel);
      const mesh = model.getObjectByName(`gem_${finger}`) as THREE.Mesh;
      const material = mesh.material as THREE.MeshStandardMaterial;
      material.color.set(deep);
      material.emissive.set(color);
      material.metalness = 0.25;
      material.roughness = 0.06;
      material.envMapIntensity = 2.6;
      const joints = [0, 1, 2].map((k) => {
        const node = model.getObjectByName(`joint_${finger}_${k}`)!;
        return { node, rest: node.quaternion.clone(), bend: REST[finger][k] };
      });
      this.stones.push({ finger, mesh, material, on: 0, dim: 1, joints, light });
    }
  }

  /** The stone at a point of the screen. The space around it counts too, so that a finger can hit it. */
  at(ray: THREE.Ray): Finger | null {
    let best: Finger | null = null;
    let closest = 0.036;
    const middle = new THREE.Vector3();
    for (const { finger, mesh } of this.stones) {
      mesh.geometry.computeBoundingSphere();
      middle.copy(mesh.geometry.boundingSphere!.center).applyMatrix4(mesh.matrixWorld);
      const away = ray.distanceToPoint(middle);
      if (away < closest) [closest, best] = [away, finger];
    }
    return best;
  }

  update(seconds: number, wanted: boolean, calm: boolean) {
    const ease = (from: number, to: number, rate: number) => from + (to - from) * (1 - Math.exp(-(calm ? 40 : rate) * seconds));
    this.presence = Math.min(1, Math.max(0, this.presence + (wanted ? seconds / (calm ? 0.1 : 1.15) : -seconds / (calm ? 0.1 : 0.45))));
    this.root.visible = this.presence > 0;
    if (!this.root.visible) return;
    if (!calm) this.time.value += seconds;
    const now = this.time.value;
    this.scan.set(this.presence, 0.66);
    this.shown.value = THREE.MathUtils.smoothstep(this.presence, 0.7, 1);
    const rise = THREE.MathUtils.smootherstep(this.presence, 0, 1);
    this.root.position.set(PLACE.x, PLACE.y - 0.05 * (1 - rise) + 0.004 * Math.sin(now * 0.8), PLACE.z);
    this.root.rotation.set(-0.05, -0.2 + 0.5 * (1 - rise) + 0.035 * Math.sin(now * 0.37), -0.06);

    let awake = 0;
    for (const stone of this.stones) {
      const mine = stone.finger === this.chosen;
      const others = this.chosen !== null && !mine;
      stone.on = ease(stone.on, mine ? 1 : 0, mine ? 3.2 : 5);
      stone.dim = ease(stone.dim, others ? 0.35 : stone.finger === this.near ? 1.9 : 1, 7);
      awake = Math.max(awake, stone.on);
      stone.light.on.value = stone.on;
      stone.light.dim.value = stone.dim;
      const breath = 0.5 + 0.5 * Math.sin(now * 1.3 + FINGERS.indexOf(stone.finger) * 1.1);
      stone.material.emissiveIntensity = ((0.2 + 0.1 * breath) * stone.dim + stone.on * (1.15 + 0.35 * Math.sin(now * 5))) * this.shown.value;
      stone.joints.forEach((joint, k) => {
        const rest = REST[stone.finger][k] + (k ? 0.025 : 0.018) * Math.sin(now * 0.9 + FINGERS.indexOf(stone.finger) * 0.7 + k * 0.5);
        const thumb = stone.finger === 'thumb' && k === 0;
        const to = thumb ? 0 : mine ? CHOSEN[k] : others ? rest + GIVE_WAY[k] : rest;
        joint.bend = ease(joint.bend, to, 5.5);
        joint.node.quaternion.copy(joint.rest).multiply(BEND.setFromAxisAngle(HINGE, -joint.bend));
      });
      if (mine) this.heart.color.value.lerp(TINT.set(STONES[stone.finger].color), 1 - Math.exp(-3 * seconds));
    }
    if (!this.chosen) this.heart.color.value.lerp(TINT.set(STONES.index.color), 1 - Math.exp(-3 * seconds));
    this.heart.on.value = awake;
  }

  dispose() {
    this.root.traverse((thing) => {
      const { geometry, material } = thing as THREE.Mesh;
      geometry?.dispose();
      for (const one of material ? [material].flat() : []) {
        for (const part of Object.values(one)) if (part instanceof THREE.Texture) part.dispose();
        one.dispose();
      }
    });
    for (const one of this.made) one.dispose();
  }
}
const BEND = new THREE.Quaternion();
const HINGE = new THREE.Vector3(1, 0, 0);
const TINT = new THREE.Color();
