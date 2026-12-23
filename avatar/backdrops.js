// Backgrounds for the character. Each one is painted once on a canvas, so it costs nothing per frame.
// Use: const look = LOOKS.midnight; scene.background = backdropTexture(THREE, 'midnight'); fitBackdrop(texture, width / height)
const W = 1600, H = 1000;

function random(seed) { return () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; }; }
function glow(g, x, y, r, color, alpha = 1, squash = 1) {
  g.save(); g.translate(x, y); g.scale(1, squash); g.globalAlpha = alpha;
  const k = g.createRadialGradient(0, 0, 0, 0, 0, r);
  for (let i = 0; i <= 10; i++) k.addColorStop(i / 10, color + Math.round(255 * (0.5 + 0.5 * Math.cos(Math.PI * i / 10))).toString(16).padStart(2, '0'));
  g.fillStyle = k; g.fillRect(-r, -r, 2 * r, 2 * r); g.restore();
}
function fill(g, stops) { const k = g.createLinearGradient(0, 0, 0, H); stops.forEach(([p, c]) => k.addColorStop(p, c)); g.fillStyle = k; g.fillRect(0, 0, W, H); }
function vignette(g, alpha) { const k = g.createRadialGradient(W / 2, H * .45, H * .35, W / 2, H * .5, W * .62); k.addColorStop(0, '#0000'); k.addColorStop(1, `rgba(0,0,0,${alpha})`); g.fillStyle = k; g.fillRect(0, 0, W, H); }
/** Fine noise, so smooth dark gradients do not show bands. */
function grain(g, amount) { const d = g.getImageData(0, 0, W, H), r = random(7); for (let i = 0; i < d.data.length; i += 4) { const n = (r() - .5) * amount; d.data[i] += n; d.data[i + 1] += n; d.data[i + 2] += n; } g.putImageData(d, 0, 0); }

const PAINT = {
  midnight(g) {
    fill(g, [[0, '#050b18'], [.6, '#0d1a2e'], [1, '#050a14']]);
    glow(g, W / 2, H * .42, 640, '#335a80', .80); glow(g, W / 2, H * .36, 330, '#8fb4d2', .30); vignette(g, .45);
  },
  aurora(g) {
    fill(g, [[0, '#0a0a22'], [.6, '#101b3c'], [1, '#060a18']]);
    glow(g, W * .30, H * .30, 560, '#6b3df0', .62); glow(g, W * .72, H * .34, 580, '#0fa7b8', .60); glow(g, W * .52, H * .12, 420, '#d14fc0', .30); glow(g, W * .5, H * .62, 520, '#2b57e0', .42, .6);
    const r = random(21); g.fillStyle = '#fff'; for (let i = 0; i < 130; i++) { g.globalAlpha = .12 + .45 * r() ** 3; g.beginPath(); g.arc(r() * W, r() * H * .75, .6 + 1.1 * r(), 0, 7); g.fill(); } g.globalAlpha = 1; vignette(g, .45);
  },
  dusk(g) {
    fill(g, [[0, '#1c1440'], [.38, '#6a2c62'], [.66, '#c9654e'], [.86, '#e39a62'], [1, '#7a3a50']]);
    glow(g, W / 2, H * .66, 560, '#ffd08a', .60, .8); vignette(g, .45);
  },
  city(g) {
    fill(g, [[0, '#0a1020'], [.7, '#14213a'], [1, '#070b14']]); glow(g, W * .5, H * .55, 760, '#35587e', .55, .6);
    const r = random(77), c = ['#ffb45e', '#ff7f50', '#6fd0ff', '#ffe2a8', '#c58bff', '#5fa8ff'];
    for (let i = 0; i < 150; i++) {
      const y = H * (.38 + .36 * Math.sqrt(r())), s = 9 + 32 * r() ** 2, x = r() * W, a = .08 + .26 * r(); g.globalAlpha = a; g.fillStyle = c[Math.floor(r() * 6)];
      g.beginPath(); g.arc(x, y, s, 0, 7); g.fill(); g.globalAlpha = a * .8; g.lineWidth = 1.6; g.strokeStyle = g.fillStyle; g.stroke();
    }
    g.globalAlpha = 1; glow(g, W / 2, H * .36, 330, '#6a92b8', .30); vignette(g, .5);
  },
  studio(g) {
    fill(g, [[0, '#c9d3de'], [.70, '#e6ebf0'], [1, '#c3ccd5']]);
    glow(g, W / 2, H * .40, 700, '#ffffff', .85);
  },
  blueprint(g) {
    fill(g, [[0, '#0a1a2b'], [1, '#081320']]); glow(g, W / 2, H * .42, 720, '#345f7c', .80);
    for (const [step, a] of [[25, .05], [100, .16]]) { g.strokeStyle = `rgba(140,205,235,${a})`; g.lineWidth = 1; g.beginPath(); for (let x = W / 2 % step; x < W; x += step) { g.moveTo(x + .5, 0); g.lineTo(x + .5, H); } for (let y = 0; y < H; y += step) { g.moveTo(0, y + .5); g.lineTo(W, y + .5); } g.stroke(); }
    g.strokeStyle = 'rgba(150,220,245,.22)'; g.lineWidth = 1.5; for (const q of [330, 420]) { g.beginPath(); g.arc(W / 2, H * .42, q, 0, 7); g.stroke(); }
    vignette(g, .6);
  },
};

/** floor: colour of the soft glow (or shadow) under the turntable. rim: colour of the two lights from behind. key: colour and strength of the main light. page: matching CSS background. */
export const LOOKS = {
  midnight: { floor: 0x39b6e8, floorPower: .20, label: 'Midnight', rim: 0x7fc4ff, rimPower: 1.5, key: 0xfff1e4, keyPower: 1.45, page: 'radial-gradient(#16365f, #050b18)' },
  aurora: { floor: 0x6a7dff, floorPower: 0.38, label: 'Aurora', rim: 0x9d8bff, rimPower: 1.7, key: 0xfff0ea, keyPower: 1.4, page: 'radial-gradient(#1c2a5e, #0a0a22)' },
  dusk: { floor: 0x3a1230, floorPower: 0.6, label: 'Dusk', rim: 0xffa565, rimPower: 2.0, key: 0xffeedd, keyPower: 1.4, page: 'linear-gradient(#1c1440, #a04a56, #170d22)' },
  city: { floor: 0x4fa0e0, floorPower: .20, label: 'City night', rim: 0x8fb8ff, rimPower: 1.5, key: 0xfff0e0, keyPower: 1.4, page: 'linear-gradient(#0a1020, #14213a, #070b14)' },
  studio: { floor: 0x33404d, floorPower: 0.55, label: 'Light studio', rim: 0xffffff, rimPower: 1.0, key: 0xfff8f0, keyPower: 1.35, page: '#dfe6ed' },
  blueprint: { floor: 0x39b6e8, floorPower: .20, label: 'Blueprint', rim: 0x7fd0ff, rimPower: 1.3, key: 0xfff1e4, keyPower: 1.45, page: '#0a1a2b' },
};

export function backdropTexture(THREE, name) {
  const c = document.createElement('canvas'); c.width = W; c.height = H;
  const g = c.getContext('2d', { willReadFrequently: true }); PAINT[name](g); grain(g, name === 'studio' ? 3 : 5);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.generateMipmaps = false; t.minFilter = THREE.LinearFilter; return t;
}
/** Fills a view of any shape without stretching: call it when the view changes size. */
export function fitBackdrop(t, aspect) { const k = aspect / (W / H); t.repeat.set(Math.min(1, k), Math.min(1, 1 / k)); t.offset.set((1 - t.repeat.x) / 2, (1 - t.repeat.y) / 2); }

/** A soft pool of light, or shadow, that seats the turntable on the ground. Add it to the scene once; call setFloor for each look. */
export function makeFloor(THREE) {
  const c = document.createElement('canvas'); c.width = c.height = 256; glow(c.getContext('2d'), 128, 128, 128, '#ffffff');
  const m = new THREE.Mesh(new THREE.PlaneGeometry(1.15, 1.15), new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(c), transparent: true, depthWrite: false, side: THREE.DoubleSide }));
  m.rotation.x = -Math.PI / 2; m.position.y = -.004; m.renderOrder = -1; return m;
}
export function setFloor(m, look) { m.material.color.set(look.floor); m.material.opacity = look.floorPower; }
