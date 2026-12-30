import * as THREE from 'three';
import { SPHERE } from './arrival';

const CYAN = '#4fd8f5';
const GOLD = '#f0b84a';
const WHITE = '#f4f7fa';
/** Thin rings of particles below the middle: size, tilt, roll, speed, how many, colour. */
const RINGS = [
  [1.13, 0.25, 0.3, 0.16, 150, GOLD],
  [1.2, 0.33, -0.36, -0.12, 170, CYAN],
  [1.06, 0.11, 0.02, 0.1, 120, WHITE],
] as const;

/** The dotted sphere that Kronos or APPOLO floats in. */
export class Orbit {
  readonly root = new THREE.Group();
  private readonly uniforms = { shown: { value: 0 }, voice: { value: 0 }, pixels: { value: 1 }, radius: { value: SPHERE.radius }, cyan: { value: new THREE.Color(CYAN) }, gold: { value: new THREE.Color(GOLD) } };
  private readonly dots = new THREE.Group();
  private readonly rings: { root: THREE.Object3D; speed: number }[] = [];
  private readonly halo: THREE.Mesh;
  private readonly made: { dispose(): void }[] = [];

  /** `small` is for phones, with fewer points. */
  constructor(small: boolean) {
    this.root.position.y = SPHERE.y;
    const count = small ? 760 : 1000;
    const at = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) {
      const y = 1 - (2 * (i + 0.5)) / count;
      const r = Math.sqrt(1 - y * y);
      at.set([Math.cos(i * 2.39996) * r * SPHERE.radius, y * SPHERE.radius, Math.sin(i * 2.39996) * r * SPHERE.radius], i * 3);
    }
    this.dots.add(this.points(at, null));
    this.root.add(this.dots);
    for (const [size, tilt, roll, speed, n, color] of RINGS) {
      const ring = new Float32Array(n * 3);
      for (let i = 0; i < n; i++) ring.set([Math.cos((i / n) * Math.PI * 2) * size * SPHERE.radius, 0, Math.sin((i / n) * Math.PI * 2) * size * SPHERE.radius], i * 3);
      const lean = new THREE.Group();
      lean.position.y = -0.42 * SPHERE.radius;
      lean.rotation.set(tilt, 0, roll, 'ZXY');
      const turning = this.points(ring, color);
      lean.add(turning);
      this.root.add(lean);
      this.rings.push({ root: turning, speed });
    }
    // The outline and the glow inside it, always facing the camera, behind whoever is in front of the middle.
    const plane = new THREE.PlaneGeometry(SPHERE.radius * 2.4, SPHERE.radius * 2.4);
    const glow = new THREE.ShaderMaterial({
      uniforms: this.uniforms,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      vertexShader: 'varying vec2 at; void main() { at = (uv - 0.5) * 2.4; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
      fragmentShader: /* glsl */ `
        uniform float shown, voice; uniform vec3 cyan, gold; varying vec2 at;
        void main() {
          float r = length(at), line = fwidth(r) * 0.8;
          float side = at.x * 0.5 + 0.5;
          vec3 rim = cyan * (1.0 - smoothstep(0.0, 0.62, side)) + gold * smoothstep(0.38, 1.0, side) + 0.06;
          float edge = 1.0 - smoothstep(line * 0.4, line * 1.6, abs(r - 1.0));
          float inside = (1.0 - smoothstep(0.2, 1.06, r)) * (0.05 + 0.07 * voice);
          gl_FragColor = vec4((rim * edge * (0.42 + 0.5 * voice) + cyan * inside) * shown, 1.0);
        }`,
    });
    this.halo = new THREE.Mesh(plane, glow);
    this.halo.renderOrder = -1;
    this.made.push(plane, glow);
    this.root.add(this.halo);
    this.root.visible = false;
  }

  private points(at: Float32Array, color: string | null) {
    const geometry = new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(at, 3));
    const material = new THREE.ShaderMaterial({
      uniforms: { ...this.uniforms, own: { value: new THREE.Color(color ?? WHITE) } },
      defines: color ? { RING: 1 } : {},
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      vertexShader: /* glsl */ `
        uniform float shown, voice, pixels, radius; uniform vec3 cyan, gold, own;
        varying vec3 vColor;
        void main() {
          vec4 seen = modelViewMatrix * vec4(position, 1.0);
          float size;
          #ifdef RING
            float big = mod(float(gl_VertexID), 25.0) < 0.5 ? 1.0 : 0.0;
            vColor = own * mix(0.55, 1.3, big);
            size = mix(0.0024, 0.0072, big);
          #else
            vec3 out3 = (seen.xyz - (viewMatrix * vec4(0.0, ${SPHERE.y}, 0.0, 1.0)).xyz) / radius;
            float edge = length(out3.xy);
            // The near side stays clear in the middle, so nothing crosses his face.
            float light = out3.z > 0.0 ? smoothstep(0.72, 1.0, edge) : 0.16 + 0.55 * edge * edge * edge;
            vColor = (out3.x > 0.25 ? gold : cyan) * light * (0.85 + 0.7 * voice);
            size = 0.0034;
          #endif
          vColor *= shown;
          gl_Position = projectionMatrix * seen;
          gl_PointSize = max(1.4, size * projectionMatrix[1][1] * pixels / gl_Position.w);
        }`,
      fragmentShader: 'varying vec3 vColor; void main() { float d = length(gl_PointCoord - 0.5) * 2.0; gl_FragColor = vec4(vColor * (1.0 - smoothstep(0.55, 1.0, d)), 1.0); }',
    });
    this.made.push(geometry, material);
    const points = new THREE.Points(geometry, material);
    points.frustumCulled = false;
    return points;
  }

  /** `shown` is from 0 to 1, `pixels` the height of the picture. */
  update(seconds: number, voice: number, shown: number, camera: THREE.Camera, pixels: number, calm: boolean) {
    this.root.visible = shown > 0.001;
    this.uniforms.shown.value = shown;
    this.uniforms.voice.value = voice;
    this.uniforms.pixels.value = pixels / 2;
    this.halo.quaternion.copy(camera.quaternion);
    if (calm) return;
    this.dots.rotation.y -= seconds * 0.14;
    for (const ring of this.rings) ring.root.rotation.y += seconds * ring.speed;
  }

  dispose() {
    for (const one of this.made) one.dispose();
  }
}
