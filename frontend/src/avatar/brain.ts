import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import modelUrl from '../../../avatar/brain.glb?url';

/** What APPOLO is doing. Speaking needs no state: he speaks whenever the connected sound isn't silent. */
export type BrainState = 'idle' | 'listening' | 'thinking' | 'extracting' | 'saving' | 'retrieving' | 'error';

/** Each state has its own movement of light. Several fade into each other. */
const WORK = { listening: 0, thinking: 1, extracting: 1, saving: 2, retrieving: 3 } as const;
const HEIGHT = 0.3;
const SIZE = 1.16;

const NOISE = /* glsl */ `
float hash(vec3 p) { p = fract(p * 0.3183099 + 0.1); p *= 17.0; return fract(p.x * p.y * p.z * (p.x + p.y + p.z)); }
float noise(vec3 x) {
  vec3 i = floor(x), f = fract(x);
  f = f * f * (3.0 - 2.0 * f);
  return mix(mix(mix(hash(i), hash(i + vec3(1, 0, 0)), f.x), mix(hash(i + vec3(0, 1, 0)), hash(i + vec3(1, 1, 0)), f.x), f.y),
             mix(mix(hash(i + vec3(0, 0, 1)), hash(i + vec3(1, 0, 1)), f.x), mix(hash(i + vec3(0, 1, 1)), hash(i + 1.0), f.x), f.y), f.z);
}`;

/** Where the light is, by place in the brain. The model is one unit long; x is left and right, y up, z to the front. */
const LIGHT = /* glsl */ `
uniform float time, voice, wrong;
uniform vec4 work; // listening, understanding, saving, looking up
varying vec3 vAt, vData;
vec3 side(vec3 p) { return vec3(abs(p.x), p.yz); }
// Hearing is in the temporal lobes: rings spread from there.
float hearing(vec3 p) { float d = distance(side(p), vec3(0.34, -0.06, 0.02)); return (0.55 + 0.45 * sin(d * 70.0 - time * 7.0)) * exp(-d * d * 22.0); }
// Understanding: quick firing, most of it in the frontal lobes.
float reading(vec3 p) { float n = noise(p * 16.0 + vec3(0.0, time * 0.5, -time * 2.2)); return smoothstep(0.58, 0.82, n) * (0.35 + 0.9 * smoothstep(-0.25, 0.4, p.z)); }
// Saving: light runs together at the hippocampus, deep in the middle.
float keeping(vec3 p) { float d = distance(side(p), vec3(0.15, -0.1, -0.02)); return exp(-d * d * 30.0) * 1.1 + pow(0.5 + 0.5 * sin(d * 26.0 + time * 6.5), 6.0) * exp(-d * 2.2); }
// Looking up: a plane passes through, and places answer as it goes by.
float finding(vec3 p) {
  float at = 0.45 * sin(time * 1.7), d = p.z - at;
  float n = noise(p * 13.0 + 4.0);
  return exp(-d * d * 2600.0) * 1.3 + smoothstep(0.62, 0.8, n) * exp(-abs(d) * 9.0) * 1.2;
}
// Always: a few places wake up and calm down.
float resting(vec3 p) { float n = noise(p * 9.0 + vec3(time * 0.11, -time * 0.07, time * 0.16)); return smoothstep(0.66, 0.86, n); }
// Speech comes from the front left (Broca's area).
float speaking(vec3 p) { float d = distance(p, vec3(0.28, 0.02, 0.16)); return exp(-d * d * 18.0); }
float firing(vec3 p) {
  return 0.38 * resting(p) + work.x * hearing(p) + work.y * reading(p) + work.z * keeping(p) + work.w * finding(p) + voice * (0.75 * speaking(p) + 0.3 * resting(p * 1.7));
}`;

export class Brain {
  readonly root = new THREE.Group();
  /** 0 to 1, how loud the voice is now. */
  level = 0;
  /** 0 when he is away, 1 when he is here. */
  presence = 0;
  private uniforms = { time: { value: 0 }, voice: { value: 0 }, wrong: { value: 0 }, work: { value: new THREE.Vector4() }, here: { value: 0 } };
  private body = new THREE.Group();
  private rings = new THREE.Group();
  private state: BrainState = 'idle';
  private audio: { analyser: AnalyserNode; node: AudioNode; wave: Float32Array<ArrayBuffer> } | null = null;
  private peak = 0.08;
  private made: { dispose(): void }[] = [];

  static async load() {
    const { scene } = await new GLTFLoader().loadAsync(modelUrl);
    return new Brain(scene);
  }

  private constructor(model: THREE.Object3D) {
    this.root.name = 'APPOLO';
    this.root.position.y = HEIGHT;
    this.root.add(this.body, this.rings);
    this.body.add(model);
    const surface = model.getObjectByName('brain') as THREE.Mesh;
    const fibres = model.getObjectByName('fibres') as THREE.LineSegments;
    surface.material = this.skin();
    fibres.material = this.nerve();
    this.made.push(surface.geometry, fibres.geometry, surface.material as THREE.Material, fibres.material as THREE.Material);
    this.drawRings();
  }

  /** Dark blue tissue that is lit from inside, with a bright edge. */
  private skin() {
    const material = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.36, metalness: 0, envMapIntensity: 0.8 });
    material.onBeforeCompile = (shader) => {
      Object.assign(shader.uniforms, this.uniforms);
      shader.vertexShader = shader.vertexShader
        .replace('#include <common>', '#include <common>\nattribute vec3 color; varying vec3 vAt, vData;')
        .replace('#include <begin_vertex>', '#include <begin_vertex>\nvAt = position; vData = color;');
      shader.fragmentShader = shader.fragmentShader
        .replace('#include <common>', `#include <common>\nuniform float here;\n${NOISE}\n${LIGHT}`)
        .replace(
          '#include <color_fragment>',
          /* glsl */ `
          float deep = vData.r, crest = vData.b;
          float little = smoothstep(0.25, 0.4, vData.g) * (1.0 - smoothstep(0.6, 0.75, vData.g)); // the cerebellum
          float stem = smoothstep(0.75, 0.95, vData.g);
          // Its fine leaves run from side to side, so they are drawn as lines around that axis.
          float leaf = atan(vAt.y + 0.17, vAt.z + 0.16) * 21.0 + 1.6 * noise(vAt * vec3(5.0, 14.0, 14.0));
          float leaves = abs(fract(leaf) - 0.5) * 2.0;
          float soft = fwidth(leaf);
          leaves = mix(smoothstep(0.1, 0.62, leaves), 0.6, clamp(soft * 1.4 - 0.25, 0.0, 1.0));
          deep = mix(deep, 1.0 - leaves, little * 0.85);
          crest = mix(crest, leaves, little * 0.8);
          vec3 low = vec3(0.0015, 0.005, 0.016), middle = vec3(0.008, 0.03, 0.085), high = vec3(0.045, 0.115, 0.24);
          diffuseColor.rgb = mix(mix(middle, high, smoothstep(0.4, 1.0, crest)), low, smoothstep(0.3, 0.8, deep));
          diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.012, 0.04, 0.1), stem * 0.6);
          // He builds up from below when he arrives.
          float edge = (here * 1.25 - 0.62) - vAt.y + 0.02 * noise(vAt * 40.0);
          if (edge < 0.0) discard;`,
        )
        .replace(
          '#include <emissivemap_fragment>',
          /* glsl */ `
          float rim = pow(1.0 - clamp(dot(normal, normalize(vViewPosition)), 0.0, 1.0), 2.6);
          float on = firing(vAt);
          vec3 cold = mix(vec3(0.16, 0.5, 1.0), vec3(1.0, 0.22, 0.12), wrong), bright = mix(vec3(0.16, 0.6, 1.15), vec3(1.0, 0.4, 0.25), wrong);
          totalEmissiveRadiance += cold * rim * (0.62 + 0.4 * voice);
          totalEmissiveRadiance += cold * smoothstep(0.55, 1.0, deep) * (0.13 + 0.6 * voice + 0.12 * (work.x + work.y + work.z + work.w)); // light from inside, through the folds
          totalEmissiveRadiance += bright * on * (0.1 + 1.0 * smoothstep(0.35, 0.9, crest));
          totalEmissiveRadiance += bright * 2.5 * exp(-edge * 60.0) * (1.0 - smoothstep(0.96, 1.0, here));`,
        );
    };
    return material;
  }

  /** Signals that run along the crests of the folds. */
  private nerve() {
    return new THREE.ShaderMaterial({
      uniforms: this.uniforms,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      vertexShader: /* glsl */ `
        attribute vec3 color; varying vec3 vAt, vData;
        void main() { vAt = position; vData = color; gl_Position = projectionMatrix * modelViewMatrix * vec4(position * 1.004, 1.0); }`,
      fragmentShader: /* glsl */ `
        uniform float here;
        ${NOISE}
        ${LIGHT}
        void main() {
          float busy = clamp(work.x + work.y + work.z + work.w + voice, 0.0, 1.0);
          float turn = time * (0.16 + 0.1 * vData.r) + vData.r * 9.0;
          float behind = fract(turn) * 1.6 - vData.g; // how far the signal has passed this point
          float fires = step(0.45 - 0.45 * busy, hash(vec3(vData.r * 91.0, floor(turn), 3.0)));
          float signal = behind > 0.0 ? exp(-behind * 13.0) : exp(behind * 90.0);
          float ends = smoothstep(0.0, 0.08, vData.g) * smoothstep(1.0, 0.92, vData.g);
          vec3 tint = mix(vec3(0.35, 0.72, 1.0), vec3(1.0, 0.4, 0.25), wrong);
          gl_FragColor = vec4(tint * (0.05 + fires * signal * (0.9 + 1.4 * busy)) * ends * smoothstep(0.9, 1.0, here), 1.0);
        }`,
    });
  }

  /** Two measuring rings around him, like a drawing of an instrument. */
  private drawRings() {
    const material = new THREE.LineBasicMaterial({ color: 0x4fb4e6, transparent: true, opacity: 0.34, depthWrite: false, blending: THREE.AdditiveBlending });
    this.made.push(material);
    const ring = (radius: number, ticks: number, long: number) => {
      const points: number[] = [];
      const at = (a: number, r: number) => points.push(Math.cos(a) * r, 0, Math.sin(a) * r);
      for (let i = 0; i < 180; i++) {
        if (i % 45 > 41) continue; // four gaps
        at((i / 180) * Math.PI * 2, radius);
        at(((i + 1) / 180) * Math.PI * 2, radius);
      }
      for (let i = 0; i < ticks; i++) {
        at((i / ticks) * Math.PI * 2, radius);
        at((i / ticks) * Math.PI * 2, radius + (i % 6 ? long : long * 2));
      }
      const geometry = new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(points, 3));
      this.made.push(geometry);
      return new THREE.LineSegments(geometry, material);
    };
    const outer = ring(0.315, 72, 0.006);
    const inner = ring(0.292, 36, -0.005);
    outer.rotation.x = 0.1;
    inner.rotation.x = -0.06;
    this.rings.add(outer, inner);
  }

  setState(state: BrainState) {
    this.state = state;
  }

  connect(context: AudioContext, node: AudioNode) {
    this.disconnect();
    const analyser = context.createAnalyser();
    analyser.fftSize = 512;
    node.connect(analyser);
    this.audio = { analyser, node, wave: new Float32Array(analyser.fftSize) };
  }

  disconnect() {
    try {
      this.audio?.node.disconnect(this.audio.analyser);
    } catch {
      // the sound is closed already
    }
    this.audio = null;
  }

  private listen(seconds: number) {
    if (!this.audio) return 0;
    this.audio.analyser.getFloatTimeDomainData(this.audio.wave);
    let sum = 0;
    for (const v of this.audio.wave) sum += v * v;
    const loud = Math.sqrt(sum / this.audio.wave.length);
    this.peak = Math.max(loud, this.peak * Math.exp(-seconds * 0.15), 0.03); // follows quiet and loud voices
    return loud < 0.004 ? 0 : Math.min(1, loud / this.peak / 0.8);
  }

  update(seconds: number, wanted: boolean) {
    const ease = (from: number, to: number, rate: number) => from + (to - from) * (1 - Math.exp(-rate * seconds));
    const u = this.uniforms;
    const now = (u.time.value += seconds);
    const loud = this.listen(seconds);
    this.level = ease(this.level, loud, loud > this.level ? 26 : 8);
    u.voice.value = this.level;
    const busy = this.state in WORK ? WORK[this.state as keyof typeof WORK] : -1;
    u.work.value.fromArray(u.work.value.toArray().map((v, i) => ease(v, i === busy ? 1 : 0, i === busy ? 7 : 3.5)));
    u.wrong.value = ease(u.wrong.value, this.state === 'error' ? 1 : 0, 5);
    this.presence = Math.min(1, Math.max(0, this.presence + (wanted ? seconds / 1.3 : -seconds / 0.4)));
    u.here.value = this.presence;
    this.root.visible = this.presence > 0;
    // It floats and breathes, and turns a little to each side, so that it never stands quite still.
    this.body.rotation.set(0.05 + 0.02 * Math.sin(now * 0.5), 1.12 + 0.3 * Math.sin(now * 0.16), 0.015 * Math.sin(now * 0.37));
    this.body.position.y = 0.006 * Math.sin(now * 0.9);
    this.body.scale.setScalar(SIZE + 0.006 * Math.sin(now * 1.3) + 0.014 * this.level);
    this.rings.rotation.y = now * 0.07;
    this.rings.scale.setScalar(0.86 + 0.14 * this.presence);
    this.rings.children[1].rotation.y = -now * (0.16 + 0.5 * u.work.value.lengthSq());
  }

  dispose() {
    this.disconnect();
    for (const thing of this.made) thing.dispose();
  }
}
