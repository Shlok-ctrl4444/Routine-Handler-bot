import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

/** The arc reactor with a tesseract inside. It lies flat (its axis points up) and its outer ring has a radius of 1. Kronos stands on it once it is open. */

const TAU = Math.PI * 2;
const STRUTS = [0, TAU / 3, (2 * TAU) / 3];
const SLOTS = 18; // three of them hold the struts instead of a coil
const CLAMPS = 8;
const BOLTS = 9;

type Point = [number, number];

/** A ring around the axis with the given cross-section, [radius, height] in order, outside faces to the right of the path. */
function turned(profile: Point[], from = 0, sweep = TAU, segments = 128) {
  const position: number[] = [];
  const normal: number[] = [];
  const index: number[] = [];
  const steps = Math.max(2, Math.round((segments * sweep) / TAU));
  for (let i = 0; i + 1 < profile.length; i++) {
    const [r0, z0] = profile[i];
    const [r1, z1] = profile[i + 1];
    const length = Math.hypot(r1 - r0, z1 - z0) || 1;
    const nr = (z0 - z1) / length;
    const nz = (r1 - r0) / length;
    const first = position.length / 3;
    for (let s = 0; s <= steps; s++) {
      const a = from + (sweep * s) / steps;
      const x = Math.cos(a);
      const y = Math.sin(a);
      position.push(x * r0, y * r0, z0, x * r1, y * r1, z1);
      normal.push(x * nr, y * nr, nz, x * nr, y * nr, nz);
      if (s < steps) {
        const k = first + s * 2;
        index.push(k, k + 1, k + 2, k + 1, k + 3, k + 2);
      }
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(position, 3));
  geometry.setAttribute('normal', new THREE.Float32BufferAttribute(normal, 3));
  geometry.setAttribute('uv', new THREE.Float32BufferAttribute(new Float32Array((position.length / 3) * 2), 2));
  geometry.setIndex(index);
  return geometry;
}

/** A turned ring with a rectangular section and small bevels that catch the light. */
const band = (r0: number, r1: number, z0: number, z1: number, bevel = 0.012, from = 0, sweep = TAU) =>
  turned([[r0, z0], [r0, z1 - bevel], [r0 + bevel, z1], [r1 - bevel, z1], [r1, z1 - bevel], [r1, z0 + bevel], [r1 - bevel, z0], [r0, z0]], from, sweep);

/** A bevelled block, centred on the x axis at radius r. */
function block(r: number, z: number, long: number, wide: number, high: number, bevel = 0.012) {
  const shape = new THREE.Shape();
  const x = long / 2 - bevel;
  const y = wide / 2 - bevel;
  shape.moveTo(-x, -y).lineTo(x, -y).lineTo(x, y).lineTo(-x, y).closePath();
  const g = new THREE.ExtrudeGeometry(shape, { depth: high - 2 * bevel, bevelEnabled: true, bevelSize: bevel, bevelThickness: bevel, bevelSegments: 1 });
  return indexed(g.translate(r, 0, z - high / 2 + bevel));
}

const indexed = (g: THREE.BufferGeometry) => {
  g.clearGroups();
  if (!g.index) g.setIndex([...Array(g.attributes.position.count).keys()]);
  return g;
};
const bolt = (r: number, z: number, size: number) =>
  indexed(mergeGeometries([new THREE.CylinderGeometry(size, size, 0.02, 20), new THREE.CylinderGeometry(size * 0.55, size * 0.55, 0.03, 6)])!.rotateX(Math.PI / 2).translate(r, 0, z));
const around = (g: THREE.BufferGeometry, angles: number[]) => mergeGeometries(angles.map((a) => g.clone().rotateZ(a)))!;
const every = (count: number, offset = 0) => Array.from({ length: count }, (_, i) => ((i + offset) / count) * TAU);

/** One loop of wire, or a flange, around the tube. */
function loop(inner: number, outer: number, z: number, thick: number, corner: number, sides: number) {
  const r = (inner + outer) / 2;
  const w = (outer - inner) / 2;
  const points: THREE.Vector3[] = [];
  for (const [sx, sz, start] of [[1, 1, 0], [-1, 1, 1], [-1, -1, 2], [1, -1, 3]]) {
    for (let i = 0; i <= 3; i++) {
      const a = ((start + i / 3) * Math.PI) / 2;
      points.push(new THREE.Vector3(r + sx * (w - corner) + corner * Math.cos(a), 0, sz * (z - corner) + corner * Math.sin(a)));
    }
  }
  const path = new THREE.CatmullRomCurve3(points, true, 'catmullrom', 0.1);
  return new THREE.TubeGeometry(path, 28, thick, sides, true);
}

/** Lightning on black: used as light inside the glass. It repeats sideways. */
function lightning(size: number, bolts: number, base: string, edges = false) {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = size;
  const g = canvas.getContext('2d')!;
  g.fillStyle = base;
  g.fillRect(0, 0, size, size);
  g.lineCap = 'round';
  g.globalCompositeOperation = 'lighter';
  const strike = (x: number, y: number, tx: number, ty: number, width: number, depth: number) => {
    const steps = 14;
    const path = new Path2D();
    path.moveTo(x, y);
    for (let i = 1; i <= steps; i++) {
      const k = i / steps;
      const jitter = i === steps ? 0 : (size / 16) * Math.sin(k * Math.PI);
      const px = x + (tx - x) * k + (Math.random() - 0.5) * jitter * 2;
      const py = y + (ty - y) * k + (Math.random() - 0.5) * jitter * 2;
      path.lineTo(px, py);
      if (depth && Math.random() < 0.3) strike(px, py, px + (Math.random() - 0.5) * size * 0.4, py + (Math.random() - 0.5) * size * 0.4, width * 0.5, depth - 1);
    }
    for (const [w, c] of [[7, '#0a4f8030'], [3, '#2fa8ff60'], [1, '#dff6ff']] as const) {
      g.lineWidth = width * w;
      g.strokeStyle = c;
      g.stroke(path);
    }
  };
  for (let i = 0; i < bolts; i++) {
    const y = Math.random() * size;
    if (edges) strike(Math.random() * size, Math.random() < 0.5 ? 0 : size, Math.random() * size, Math.random() * size, size / 420, 1);
    else strike(0, y, size, y, size / 200, 1);
  }
  if (edges) {
    // Brighter towards the rim, like thick glass.
    for (const [inset, width, c] of [[0, 0.16, '#1c7fc420'], [0, 0.07, '#3fb4f050'], [0, 0.018, '#d8f6ff']] as const) {
      g.lineWidth = size * width;
      g.strokeStyle = c;
      g.strokeRect(inset, inset, size, size);
    }
  }
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
  texture.anisotropy = 4;
  return texture;
}

function haze(color: number, size: number) {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 128;
  const g = canvas.getContext('2d')!;
  const fade = g.createRadialGradient(64, 64, 0, 64, 64, 64);
  for (const [at, c] of [[0, '#fff'], [0.2, '#ffffff80'], [0.55, '#ffffff1c'], [1, '#fff0']] as const) fade.addColorStop(at, c);
  g.fillStyle = fade;
  g.fillRect(0, 0, 128, 128);
  const sprite = new THREE.Sprite(
    new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(canvas), color, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending }),
  );
  sprite.scale.setScalar(size);
  return sprite;
}

const PLATE = 1.72; // how far the printed scale reaches
/** Drawn on the floor around the reactor: its scale in degrees, or the turning arrows beside it. */
function dialTexture(arrows: boolean, size: number) {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = size;
  const g = canvas.getContext('2d')!;
  const k = size / 2 / PLATE;
  g.translate(size / 2, size / 2);
  g.strokeStyle = g.fillStyle = '#7fd4ff';
  g.lineCap = 'butt';
  const arc = (r: number, a: number, b: number, width: number, alpha = 1) => {
    g.globalAlpha = alpha;
    g.lineWidth = width;
    g.beginPath();
    g.arc(0, 0, r * k, a - Math.PI / 2, b - Math.PI / 2);
    g.stroke();
  };
  if (!arrows) arc(1.13, 0, TAU, 4, 0.9);
  for (let d = 0; d < 360 && !arrows; d += 2) {
    const major = d % 30 === 0;
    g.save();
    g.rotate((d / 360) * TAU);
    g.globalAlpha = major ? 1 : 0.6;
    const width = major ? 7 : 3;
    g.fillRect(-width / 2, -(major ? 1.225 : d % 10 ? 1.175 : 1.2) * k, width, (major ? 0.075 : d % 10 ? 0.025 : 0.05) * k);
    g.restore();
  }
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  g.globalAlpha = 1;
  g.font = `600 ${0.098 * k}px Rajdhani, sans-serif`;
  for (let d = 0; d < 360 && !arrows; d += 30) {
    const a = (d / 360) * TAU;
    g.fillText(`${d}°`, Math.sin(a) * 1.335 * k, -Math.cos(a) * 1.335 * k);
  }
  for (const side of arrows ? [1, -1] : []) {
    const mid = side * (TAU / 4);
    arc(1.56, mid - 0.34, mid + 0.34, 15, 1);
    for (const end of [-1, 1]) {
      const a = mid + end * 0.34;
      g.save();
      g.rotate(a);
      g.translate(0, -1.56 * k);
      g.beginPath();
      g.moveTo(end * 0.1 * k, 0);
      g.lineTo(-end * 0.01 * k, -0.05 * k);
      g.lineTo(-end * 0.01 * k, 0.05 * k);
      g.fill();
      g.restore();
    }
    arc(1.68, mid - 0.5, mid + 0.5, 3, 0.5);
    for (const [a, b] of [[0.62, 0.8], [0.84, 0.88]]) arc(1.56, side * a - (side < 0 ? b - a : 0), side * a + (side > 0 ? b - a : 0), 8, 0.35);
  }
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 8;
  return texture;
}

/** The corners of a tesseract, turned by `a` in the fourth dimension and seen from there. The first 8 belong to one cube, the last 8 to the other. */
function corners(a: number, half: number, out: THREE.Vector3[]) {
  const c = Math.cos(a);
  const s = Math.sin(a);
  for (let i = 0; i < 16; i++) {
    const y = i & 2 ? 1 : -1;
    const w = i & 8 ? 1 : -1;
    const y4 = c * y - s * w;
    const near = 1.62 / (2.62 - (s * y + c * w));
    out[i].set((i & 1 ? 1 : -1) * near, (i & 4 ? 1 : -1) * near, y4 * near).multiplyScalar(half);
  }
  return out;
}
/** The 24 faces, as corner numbers, with the 6 of the outer cube and the 6 of the inner one marked. */
const FACES = (() => {
  const faces: { corners: number[]; cube: boolean }[] = [];
  for (let p = 0; p < 4; p++)
    for (let q = p + 1; q < 4; q++)
      for (let i = 0; i < 16; i++) if (!(i & (1 << p)) && !(i & (1 << q))) faces.push({ corners: [i, i | (1 << p), i | (1 << p) | (1 << q), i | (1 << q)], cube: q < 3 });
  return faces;
})();

export class Reactor {
  /** Add this to the scene. */
  readonly root = new THREE.Group();
  private readonly rotor = new THREE.Group();
  private readonly core = new THREE.Group();
  private readonly dial: THREE.Mesh<THREE.PlaneGeometry, THREE.MeshBasicMaterial>;
  /** For screens wide enough to show them. */
  readonly arrows: THREE.Mesh<THREE.PlaneGeometry, THREE.MeshBasicMaterial> | null;
  private readonly swept: THREE.Mesh<THREE.RingGeometry, THREE.MeshBasicMaterial>;
  private readonly plasma: THREE.MeshStandardMaterial;
  private readonly strips: THREE.MeshStandardMaterial;
  private readonly glass: THREE.MeshBasicMaterial;
  private readonly links: THREE.MeshBasicMaterial;
  private readonly hazes: THREE.Sprite[];
  private readonly lamp = new THREE.PointLight(0x49c4ff, 0, 0, 1.6);
  private readonly arcs: THREE.Mesh<THREE.BufferGeometry, THREE.MeshBasicMaterial>;
  private readonly points = Array.from({ length: 16 }, () => new THREE.Vector3());
  private shownAngle = 0;
  private time = 0;
  private spark = 0;
  /** How strongly it glows, from 0 to about 1.5. It follows `drive`. */
  private power = 0;
  /** Where it is turned to, in degrees clockwise. */
  angle = 0;
  /** Set to 1 while the user turns it, and to more when it opens. */
  drive = 0;
  /** From 0, with the tesseract in it, to 1, when it is the floor under Kronos. */
  open = 0;

  /** `small` is for phones: a smaller scale, and no arrows, because they never fit there. */
  constructor(small: boolean) {
    const metal = new THREE.MeshStandardMaterial({ color: 0x787f86, metalness: 0.9, roughness: 0.42, envMapIntensity: 2.8 });
    const edge = new THREE.MeshStandardMaterial({ color: 0x8b949c, metalness: 1, roughness: 0.32, envMapIntensity: 2.2 });
    const dark = new THREE.MeshStandardMaterial({ color: 0x1a2026, metalness: 0.85, roughness: 0.5, envMapIntensity: 1.7 });
    const copper = new THREE.MeshStandardMaterial({ color: 0xc27a4c, metalness: 1, roughness: 0.34, envMapIntensity: 2.4 });
    const charge = lightning(512, 7, '#0b4a75');
    charge.repeat.set(8, 1);
    this.plasma = new THREE.MeshStandardMaterial({ color: 0x05202e, roughness: 0.12, metalness: 0, emissive: 0xffffff, emissiveMap: charge });
    this.strips = new THREE.MeshStandardMaterial({ color: 0x06202c, emissive: 0x58c8ff });

    const add = (material: THREE.Material, ...parts: THREE.BufferGeometry[]) => {
      const mesh = new THREE.Mesh(mergeGeometries(parts.map((p) => { indexed(p); if (!p.attributes.uv) p.setAttribute('uv', new THREE.Float32BufferAttribute(new Float32Array(p.attributes.position.count * 2), 2)); return p; }))!, material);
      this.rotor.add(mesh);
      return mesh;
    };

    // Outer ring, with a clamp and a light in turn. The clamp at 0 carries the pointer.
    const clamps = every(CLAMPS).map((a) => a + Math.PI / 2);
    add(metal, band(0.845, 0.985, -0.03, 0.075), around(block(0.915, 0.022, 0.2, 0.11, 0.17), clamps));
    add(dark, band(0.86, 0.965, -0.075, -0.03, 0.006), band(0.835, 1, -0.12, -0.075, 0.01), turned([[0.0001, -0.115], [0.86, -0.115]]));
    add(edge,
      around(mergeGeometries([block(0.915, 0.022, 0.215, 0.022, 0.185, 0.005).translate(0, 0.066, 0), block(0.915, 0.022, 0.215, 0.022, 0.185, 0.005).translate(0, -0.066, 0)])!, clamps),
      around(bolt(0.915, 0.112, 0.019), clamps));
    const lights: THREE.BufferGeometry[] = [];
    const wells: THREE.BufferGeometry[] = [];
    for (const a of clamps) {
      wells.push(band(0.888, 0.942, 0.07, 0.079, 0.003, a + 0.15, TAU / CLAMPS - 0.3));
      lights.push(band(0.902, 0.927, 0.07, 0.086, 0.004, a + 0.18, TAU / CLAMPS - 0.36));
    }
    add(dark, ...wells);
    add(this.strips, ...lights, band(0.565, 0.58, -0.1, -0.085, 0.003), band(0.39, 0.402, -0.11, -0.095, 0.003), band(0.812, 0.826, -0.1, -0.09, 0.003));

    // The glass tube and its copper coils.
    const tube = new THREE.TorusGeometry(0.695, 0.066, 18, 144);
    this.rotor.add(new THREE.Mesh(tube, this.plasma));
    const slots = every(SLOTS).filter((_, i) => i % (SLOTS / 3)).map((a) => a + Math.PI / 2);
    const wires: THREE.BufferGeometry[] = [];
    const flanges: THREE.BufferGeometry[] = [];
    for (let i = 0; i < BOLTS; i++) wires.push(loop(0.612, 0.778, 0.084, 0.0085, 0.03, 6).rotateZ((i - (BOLTS - 1) / 2) * 0.0215));
    for (const side of [-1, 1]) flanges.push(loop(0.6, 0.79, 0.096, 0.0125, 0.035, 6).rotateZ(side * 0.112));
    const coil = (geometry: THREE.BufferGeometry, material: THREE.Material) => {
      const mesh = new THREE.InstancedMesh(geometry, material, slots.length);
      slots.forEach((a, i) => mesh.setMatrixAt(i, new THREE.Matrix4().makeRotationZ(a)));
      this.rotor.add(mesh);
    };
    coil(mergeGeometries(wires)!, copper);
    coil(mergeGeometries(flanges)!, edge);
    add(copper, ...[0.8, 0.812].map((r) => new THREE.TorusGeometry(r, 0.005, 6, 128).translate(0, 0, -0.05)), new THREE.TorusGeometry(0.585, 0.005, 6, 128).translate(0, 0, -0.04));

    // The inner cage: two rails with rungs, and clamps that hold the field.
    const rungs = every(48);
    const inner = every(CLAMPS).map((a) => a + Math.PI / 2);
    add(metal, band(0.452, 0.468, 0.03, 0.085, 0.004), band(0.522, 0.542, 0.03, 0.085, 0.004), around(block(0.495, 0.055, 0.06, 0.011, 0.03, 0.002), rungs), around(block(0.495, 0.055, 0.115, 0.082, 0.085, 0.01), inner));
    add(edge, around(bolt(0.495, 0.1, 0.017), inner));
    add(dark, band(0.43, 0.56, -0.1, -0.05, 0.008), around(block(0.495, -0.02, 0.05, 0.04, 0.12, 0.004), inner));
    // Three struts tie the cage to the outer ring.
    const struts = STRUTS.map((a) => a + Math.PI / 2);
    add(metal, around(mergeGeometries([block(0.69, 0.088, 0.36, 0.022, 0.05, 0.004).translate(0, 0.04, 0), block(0.69, 0.088, 0.36, 0.022, 0.05, 0.004).translate(0, -0.04, 0), block(0.72, 0.1, 0.11, 0.11, 0.05, 0.008)])!, struts));
    add(edge, around(bolt(0.69, 0.128, 0.013), struts));
    // The pointer.
    const arrow = new THREE.Shape();
    arrow.moveTo(1.1, 0).lineTo(1.03, 0.036).lineTo(1.03, -0.036).closePath();
    add(this.strips, new THREE.ExtrudeGeometry(arrow, { depth: 0.012, bevelEnabled: false }).rotateZ(Math.PI / 2).translate(0, 0, 0.06), block(0.915, 0.122, 0.11, 0.012, 0.012, 0.002).rotateZ(Math.PI / 2).translate(0.035, 0, 0), block(0.915, 0.122, 0.11, 0.012, 0.012, 0.002).rotateZ(Math.PI / 2).translate(-0.035, 0, 0));

    // The tesseract: glass faces that are rebuilt as it turns.
    const uv = FACES.flatMap(() => [0, 0, 1, 0, 1, 1, 0, 1]);
    const glassGeometry = (cube: boolean) => {
      const g = new THREE.BufferGeometry();
      const count = FACES.filter((f) => f.cube === cube).length;
      g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(count * 12), 3));
      g.setAttribute('uv', new THREE.Float32BufferAttribute(uv.slice(0, count * 8), 2));
      g.setIndex(Array.from({ length: count }, (_, i) => [0, 1, 2, 0, 2, 3].map((v) => v + i * 4)).flat());
      return g;
    };
    const clear = { transparent: true, depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending } as const;
    this.glass = new THREE.MeshBasicMaterial({ ...clear, map: lightning(512, 4, '#0d4a78', true) });
    this.links = new THREE.MeshBasicMaterial({ ...clear, map: lightning(256, 0, '#06243c', true) });
    for (const [cube, material] of [[true, this.glass], [false, this.links]] as const) {
      const mesh = new THREE.Mesh(glassGeometry(cube), material);
      mesh.frustumCulled = false;
      mesh.userData.faces = FACES.filter((f) => f.cube === cube);
      this.core.add(mesh);
    }
    this.hazes = [haze(0x1687e0, 1.5), haze(0xbfeeff, 0.42)];
    this.core.add(...this.hazes);
    this.core.position.z = 0.2;

    // Sparks from the tesseract to the cage.
    const sparks = new THREE.BufferGeometry();
    sparks.setAttribute('position', new THREE.BufferAttribute(new Float32Array(10 * 9 * 12 * 3), 3).setUsage(THREE.DynamicDrawUsage));
    this.arcs = new THREE.Mesh(sparks, new THREE.MeshBasicMaterial({ ...clear, color: new THREE.Color(0.9, 2.1, 3) }));
    this.arcs.frustumCulled = false;

    const print = (arrows: boolean) => {
      const mesh = new THREE.Mesh(new THREE.PlaneGeometry(PLATE * 2, PLATE * 2), new THREE.MeshBasicMaterial({ map: dialTexture(arrows, small ? 1024 : 2048), transparent: true, depthWrite: false }));
      mesh.position.z = -0.1;
      return mesh;
    };
    this.dial = print(false);
    this.arrows = small ? null : print(true);
    if (this.arrows) {
      this.arrows.position.z = 0;
      this.dial.add(this.arrows);
    }
    this.swept = new THREE.Mesh(new THREE.RingGeometry(1.06, 1.13, 128, 1), new THREE.MeshBasicMaterial({ ...clear, color: 0x49c4ff }));
    this.swept.renderOrder = 1;
    this.swept.position.z = 0.02; // above the floor, so the far side isn't hidden behind the ring
    this.lamp.position.z = 0.32;

    const plane = new THREE.Group();
    plane.rotation.x = -Math.PI / 2;
    plane.add(this.dial, this.swept, this.rotor, this.core, this.arcs, this.lamp);
    this.root.add(plane);
    this.update(0);
  }

  /** The direction from the middle to a point on its surface, in degrees clockwise from the far side. */
  angleAt(ray: THREE.Ray) {
    const flat = new THREE.Plane(new THREE.Vector3(0, 1, 0), -this.root.getWorldPosition(new THREE.Vector3()).y);
    const hit = ray.intersectPlane(flat, new THREE.Vector3());
    if (!hit) return null;
    this.root.worldToLocal(hit);
    return (Math.atan2(hit.x, -hit.z) * 180) / Math.PI;
  }

  update(seconds: number, voice = 0) {
    this.time += seconds;
    this.power += (this.drive - this.power) * Math.min(1, seconds * (this.drive > this.power ? 7 : 2.2));
    this.shownAngle += (this.angle - this.shownAngle) * (seconds ? Math.min(1, seconds * 18) : 1);
    const { power, open, time } = this;
    const flicker = 1 + power * 0.1 * Math.sin(time * 41) * Math.sin(time * 17);
    this.rotor.rotation.z = (-this.shownAngle * Math.PI) / 180;
    this.plasma.emissiveIntensity = (1.2 + 1.3 * power + 2 * voice) * flicker;
    this.plasma.emissiveMap!.offset.x = -time * (0.05 + 0.25 * power);
    this.strips.emissiveIntensity = (1 + 1.1 * power + 1.4 * voice) * flicker;

    const show = 1 - open;
    this.core.visible = show > 0.01;
    this.dial.material.opacity = (0.5 + 0.5 * Math.min(1, power)) * show;
    if (this.arrows) this.arrows.material.opacity = this.dial.material.opacity;
    this.dial.visible = this.swept.visible = this.dial.material.opacity > 0.01;
    // The part of the scale it has been turned over lights up.
    const turned = ((this.shownAngle % 360) + 360) % 360;
    this.swept.geometry.setDrawRange(0, Math.round((turned / 360) * 128) * 6);
    this.swept.rotation.set(Math.PI, 0, -Math.PI / 2);
    this.swept.material.opacity = 0.75 * Math.min(1, power) * show;
    this.lamp.intensity = (0.2 + 0.32 * power) * show * flicker;

    if (this.core.visible) {
      corners(this.shownAngle * (Math.PI / 180) * 0.5 + 0.12 * Math.sin(time * 0.5), 0.315, this.points);
      for (const child of this.core.children) {
        const faces = child.userData.faces as typeof FACES | undefined;
        if (!faces) continue;
        const at = (child as THREE.Mesh).geometry.attributes.position as THREE.BufferAttribute;
        faces.forEach((f, i) => f.corners.forEach((c, j) => at.setXYZ(i * 4 + j, this.points[c].x, this.points[c].y, this.points[c].z)));
        at.needsUpdate = true;
      }
      this.core.rotation.z = Math.PI / 4 + 5 * open * open + 0.06 * Math.sin(time * 0.7);
      // It falls together into a point as the reactor opens.
      this.core.scale.setScalar((1 + 0.03 * Math.sin(time * 1.6)) * (1 - 0.94 * open * open));
      this.glass.opacity = (0.6 + 0.12 * power) * Math.sqrt(show) * flicker;
      this.links.opacity = (0.35 + 0.12 * power) * show;
      this.hazes[0].material.opacity = (0.22 + 0.14 * power) * show;
      this.hazes[1].material.opacity = (0.6 + 0.2 * Math.min(1, power)) * show * flicker;
    }

    const active = Math.max(0.3, Math.min(1, power)) * show;
    this.arcs.visible = active > 0.02;
    this.arcs.material.opacity = active;
    this.spark -= seconds;
    if (this.arcs.visible && this.spark <= 0) {
      this.spark = 0.06 + (1 - Math.min(1, power)) * 0.12;
      this.strike(power > 0.25 ? 10 : 4);
    }
  }

  private strike(count: number) {
    const at = this.arcs.geometry.attributes.position as THREE.BufferAttribute;
    const a = new THREE.Vector3();
    const b = new THREE.Vector3();
    const p = new THREE.Vector3();
    const q = new THREE.Vector3();
    let n = 0;
    const quad = (dx: number, dy: number, dz: number) => {
      for (const [v, s] of [[p, -1], [q, -1], [q, 1], [p, -1], [q, 1], [p, 1]] as const) at.setXYZ(n++, v.x + dx * s, v.y + dy * s, v.z + dz * s);
    };
    for (let i = 0; i < count; i++) {
      const angle = Math.random() * TAU;
      a.set(Math.cos(angle) * 0.24, Math.sin(angle) * 0.24, 0.05 + Math.random() * 0.25);
      const out = angle + (Math.random() - 0.5) * 0.5;
      const far = Math.random() < 0.3 ? 0.63 : 0.455;
      b.set(Math.cos(out) * far, Math.sin(out) * far, 0.04);
      p.copy(a);
      for (let s = 1; s <= 9; s++) {
        const wild = s === 9 ? 0 : 0.045;
        q.lerpVectors(a, b, s / 9).add(new THREE.Vector3((Math.random() - 0.5) * wild, (Math.random() - 0.5) * wild, (Math.random() - 0.5) * wild));
        const thin = 0.0026;
        quad(thin, thin, 0);
        quad(0, 0, thin);
        p.copy(q);
      }
    }
    this.arcs.geometry.setDrawRange(0, n);
    at.needsUpdate = true;
  }

  dispose() {
    this.root.traverse((o) => {
      if (!(o instanceof THREE.Mesh) && !(o instanceof THREE.Sprite)) return;
      o.geometry.dispose();
      const m = o.material as THREE.MeshStandardMaterial;
      m.map?.dispose();
      m.emissiveMap?.dispose();
      m.dispose();
    });
  }
}
