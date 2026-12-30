import * as THREE from 'three';

/** How Kronos or APPOLO arrives when the lock opens: the tesseract falls together, light spirals up from the reactor and builds him from the bottom up, and what is left spreads into a sphere around him. All times are in seconds after the turn. */

const CYAN = new THREE.Color('#4fd8f5');
const GOLD = new THREE.Color('#f0b84a');
/** The middle and size of the sphere the last particles spread into. */
export const SPHERE = { y: 0.301, radius: 0.29 };
/** The light starts here, on the reactor's coils. */
const RING = { y: -0.03, radius: 0.28 };

const FORM = 0.85; // his lowest point is reached
const FORM_FOR = 0.8; // and this much later his highest
const FLIGHT = 0.75;
const END = 2.9;
/** The camera's way from the lock to him. The page may appear when it has ended. */
const GLIDE = [0.2, 1.7] as const;
export const PAGE_AT_MS = 1750;

const smooth = (from: number, to: number, at: number) => THREE.MathUtils.smootherstep(at, from, to);

/** Points spread evenly over everything `root` shows, where they are now. */
export function surface(root: THREE.Object3D, count: number) {
  root.updateWorldMatrix(true, true);
  const meshes: { mesh: THREE.Mesh; at: (i: number) => number; sums: Float32Array }[] = [];
  const [a, b, c] = [new THREE.Vector3(), new THREE.Vector3(), new THREE.Vector3()];
  let total = 0;
  root.traverse((thing) => {
    const mesh = thing as THREE.Mesh;
    if (!mesh.isMesh || (mesh.material as THREE.Material).transparent) return;
    const { index, attributes } = mesh.geometry;
    const at = (i: number) => (index ? index.getX(i) : i);
    const sums = new Float32Array(Math.floor((index ?? attributes.position).count / 3));
    const size = mesh.matrixWorld.getMaxScaleOnAxis() ** 2;
    for (let i = 0; i < sums.length; i++) {
      a.fromBufferAttribute(attributes.position, at(i * 3));
      b.fromBufferAttribute(attributes.position, at(i * 3 + 1)).sub(a);
      c.fromBufferAttribute(attributes.position, at(i * 3 + 2)).sub(a);
      total += b.cross(c).length() * size;
      sums[i] = total;
    }
    if (sums.length) meshes.push({ mesh, at, sums });
  });
  const points = new Float32Array(count * 3);
  for (let n = 0; n < count && total; n++) {
    const pick = Math.random() * total;
    const { mesh, at, sums } = meshes.find((m) => m.sums[m.sums.length - 1] >= pick) ?? meshes[meshes.length - 1];
    let low = 0;
    let high = sums.length - 1;
    while (low < high) {
      const middle = (low + high) >> 1;
      if (sums[middle] < pick) low = middle + 1;
      else high = middle;
    }
    mesh.getVertexPosition(at(low * 3 + Math.floor(Math.random() * 3)), a).applyMatrix4(mesh.matrixWorld).toArray(points, n * 3);
  }
  return points;
}

/** Lets a model be shown up to a height, with a bright edge there. */
export class Scan {
  private readonly height = { value: 10 };

  constructor(root: THREE.Object3D) {
    const compile = (shader: THREE.WebGLProgramParametersWithUniforms) => {
      shader.uniforms.scanAt = this.height;
      shader.vertexShader = shader.vertexShader
        .replace('#include <common>', '#include <common>\nvarying float vScan;')
        .replace('#include <project_vertex>', '#include <project_vertex>\nvScan = (modelMatrix * vec4(transformed, 1.0)).y;');
      shader.fragmentShader = shader.fragmentShader
        .replace('#include <common>', '#include <common>\nuniform float scanAt; varying float vScan;')
        .replace('#include <clipping_planes_fragment>', '#include <clipping_planes_fragment>\nif (vScan > scanAt) discard;')
        .replace('#include <opaque_fragment>', '#include <opaque_fragment>\ngl_FragColor.rgb += vec3(0.25, 1.0, 1.6) * exp((vScan - scanAt) * 130.0) + vec3(0.05, 0.22, 0.36) * exp((vScan - scanAt) * 22.0);');
    };
    root.traverse((thing) => {
      const { material } = thing as THREE.Mesh;
      for (const one of material ? [material].flat() : []) one.onBeforeCompile = compile;
    });
  }

  /** From 0, nothing of him, to 1, all of him. */
  set(shown: number, top: number) {
    this.height.value = shown >= 1 ? 10 : -0.12 + (top + 0.14) * shown;
  }
}

export class Arrival {
  readonly root = new THREE.Group();
  private readonly uniforms = { time: { value: 0 }, pixels: { value: 1 }, top: { value: 0.5 } };
  private readonly wave: THREE.Mesh<THREE.RingGeometry, THREE.MeshBasicMaterial>;
  private readonly points: THREE.Points<THREE.BufferGeometry, THREE.ShaderMaterial>;
  private time = 0;

  /** `form` are the points of the one who arrives. Without him only the reactor opens. */
  constructor(form: Float32Array | null, private readonly calm: boolean) {
    const built = form ? form.length / 3 : 0;
    const count = built + Math.round(built * 0.35);
    const place = new Float32Array(count * 3);
    const seed = new Float32Array(count * 4);
    if (form) place.set(form);
    let top = 0.1;
    for (let i = 0; i < built; i++) top = Math.max(top, place[i * 3 + 1]);
    this.uniforms.top.value = top;
    const out = new THREE.Vector3();
    for (let i = 0; i < count; i++) {
      const free = i >= built;
      if (free) out.randomDirection().multiplyScalar(SPHERE.radius).add(new THREE.Vector3(0, SPHERE.y, 0)).toArray(place, i * 3);
      // The sphere is cyan on the left and gold on the right.
      const gold = free ? place[i * 3] > SPHERE.radius * 0.25 : Math.random() < 0.34;
      seed.set([Math.random(), Math.random(), gold ? 1 : 0, free ? 1 : 0], i * 4);
    }
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.BufferAttribute(place, 3));
    geometry.setAttribute('seed', new THREE.BufferAttribute(seed, 4));
    const material = new THREE.ShaderMaterial({
      uniforms: { ...this.uniforms, cyan: { value: CYAN }, gold: { value: GOLD } },
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      vertexShader: /* glsl */ `
        uniform float time, pixels, top;
        uniform vec3 cyan, gold;
        attribute vec4 seed; // two random numbers, whether it is gold, whether it goes to the sphere
        varying vec3 vColor;
        void main() {
          float up = clamp(position.y / top, 0.0, 1.0);
          float there = ${FORM.toFixed(2)} + ${FORM_FOR.toFixed(2)} * up + 0.12 * (seed.x - 0.5) + 0.25 * seed.w;
          float k = clamp((time - there) / ${FLIGHT.toFixed(2)} + 1.0, 0.0, 1.0);
          float near = 1.0 - pow(1.0 - k, 2.4);
          // A spiral from the coils to its place.
          float turn = atan(position.z, position.x) + (1.0 - near) * (2.4 + 1.8 * seed.y);
          float wide = mix(${RING.radius.toFixed(2)} + 0.09 * (seed.x - 0.5), length(position.xz), near) + 0.07 * sin(k * 3.1416) * seed.y;
          float high = mix(${RING.y.toFixed(2)}, position.y, k * k * (3.0 - 2.0 * k));
          turn += seed.w * max(0.0, time - there) * 0.14; // the sphere keeps turning
          vec3 at = vec3(cos(turn) * wide, high, sin(turn) * wide);
          float light = smoothstep(0.0, 0.18, k);
          light *= mix(1.0 - smoothstep(0.02, 0.3, time - there), 0.75 * (1.0 - smoothstep(2.0, ${END.toFixed(2)}, time)), seed.w);
          vColor = mix(cyan, gold, seed.z) * light * (1.1 + 1.3 * seed.y);
          gl_Position = projectionMatrix * viewMatrix * vec4(at, 1.0);
          gl_PointSize = light > 0.002 ? max(1.5, (0.0028 + 0.0034 * seed.x) * projectionMatrix[1][1] * pixels / gl_Position.w) : 0.0;
        }`,
      fragmentShader: /* glsl */ `
        varying vec3 vColor;
        void main() {
          float d = length(gl_PointCoord - 0.5) * 2.0;
          gl_FragColor = vec4(vColor * smoothstep(1.0, 0.15, d), 1.0);
        }`,
    });
    this.points = new THREE.Points(geometry, material);
    this.points.frustumCulled = false;
    this.wave = new THREE.Mesh(
      new THREE.RingGeometry(0.975, 1, 128),
      new THREE.MeshBasicMaterial({ color: CYAN, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide }),
    );
    this.wave.rotation.x = -Math.PI / 2;
    this.wave.position.y = RING.y - 0.03;
    this.root.add(this.points, this.wave);
    this.root.visible = !calm;
    this.update(0, 1);
  }

  /** `pixels` is the height of the picture. */
  update(seconds: number, pixels: number) {
    this.time += seconds * (this.calm ? 3 : 1);
    this.uniforms.time.value = this.time;
    this.uniforms.pixels.value = pixels / 2;
    const k = THREE.MathUtils.clamp((this.time - 0.5) / 0.95, 0, 1);
    this.wave.scale.setScalar(0.42 + 1.5 * (1 - (1 - k) ** 3));
    this.wave.material.opacity = k > 0 ? 0.55 * (1 - k) ** 1.6 : 0;
  }

  /** How far the camera has come from the lock to him. */
  get glide() {
    return smooth(...GLIDE, this.time);
  }
  /** How far the reactor has opened. */
  get opened() {
    return smooth(0.2, 0.62, this.time);
  }
  /** The light when the tesseract falls together. */
  get burst() {
    return Math.exp(-(((this.time - 0.55) / 0.2) ** 2));
  }
  /** How much of him there is. */
  get shown() {
    return THREE.MathUtils.clamp((this.time - FORM - 0.02) / (FORM_FOR + 0.08), 0, 1);
  }
  /** The reactor falls away once its light has risen, from 1 to 0. */
  get ground() {
    return 1 - smooth(1.05, 1.7, this.time);
  }
  /** The sphere that stays, as the one made of this light fades. */
  get sphere() {
    return smooth(1.9, END - 0.1, this.time);
  }
  get over() {
    return this.time > END;
  }

  dispose() {
    for (const { geometry, material } of [this.points, this.wave]) {
      geometry.dispose();
      material.dispose();
    }
  }
}
