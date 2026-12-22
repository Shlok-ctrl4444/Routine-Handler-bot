// Drives avatar.glb: glow, mouth, blinking, gaze and small head movement.
// No dependencies. Works with plain three.js or React Three Fiber.
//
//   const gltf = await new GLTFLoader().loadAsync('/avatar.glb');
//   scene.add(gltf.scene);
//   const avatar = new AvatarController(gltf.scene);
//   avatar.connect(audioContext, ttsSourceNode);   // any AudioNode that carries the TTS voice
//   avatar.setState('listening');                  // 'idle' | 'listening' | 'thinking'
//   avatar.update(deltaSeconds);                   // once per frame
//
// Speaking needs no state change: the avatar speaks whenever the connected audio has sound.
// connect() only listens. Connect your source to audioContext.destination yourself to hear it.

const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const ease = (from, to, rate, dt) => from + (to - from) * (1 - Math.exp(-rate * dt));

// Brightness of each glowing part: resting level and how much the voice adds.
const GLOW = {
  glow_headphone_L: [0.5, 2.6], glow_headphone_R: [0.5, 2.6],
  glow_collar: [0.45, 2.6],
  glow_chest_L: [0.5, 2.2], glow_chest_R: [0.5, 2.2],
  glow_shoulder_L: [0.4, 2.0], glow_shoulder_R: [0.4, 2.0],
  glow_base_inner: [0.45, 2.0], glow_base_outer: [0.4, 1.8],
};

export class AvatarController {
  constructor(root) {
    this.root = root;
    this.head = root.getObjectByName('head_group');
    this.eyes = ['eye_L', 'eye_R'].map((n) => root.getObjectByName(n));
    this.glow = {}; this.morphs = []; this.grid = [];
    root.traverse((o) => {
      if (!o.isMesh) return;
      if (GLOW[o.name]) this.glow[o.name] = o.material;
      if (o.name === 'beam') this.beam = o.material;
      if (o.material.name === 'armour_silver') this.grid.push(o.material);
      if (o.morphTargetDictionary) this.morphs.push(o);
    });
    this.state = 'idle'; this.level = 0; this.time = 0;
    this.mouth = { jawOpen: 0, mouthFunnel: 0, mouthClose: 0, mouthSmile: 0 };
    this.nextBlink = 2; this.blink = 0; this.gaze = [0, 0]; this.gazeTo = [0, 0]; this.nextGaze = 1.5; this.peak = 0.08;
  }

  connect(ctx, node) {
    this.disconnect();
    const a = ctx.createAnalyser(); a.fftSize = 1024; a.smoothingTimeConstant = 0.3;
    node.connect(a);
    this.audio = { a, node, wave: new Float32Array(a.fftSize), freq: new Uint8Array(a.frequencyBinCount), hz: ctx.sampleRate / a.fftSize };
  }
  disconnect() { if (this.audio) { try { this.audio.node.disconnect(this.audio.a); } catch { /* already gone */ } this.audio = null; } }

  setState(s) { this.state = s; }
  setMorph(name, v) { for (const m of this.morphs) { const i = m.morphTargetDictionary[name]; if (i !== undefined) m.morphTargetInfluences[i] = v; } }

  _listen(dt) {
    if (!this.audio) return { loud: 0, round: 0 };
    const { a, wave, freq, hz } = this.audio;
    a.getFloatTimeDomainData(wave); a.getByteFrequencyData(freq);
    let s = 0; for (const v of wave) s += v * v;
    const rms = Math.sqrt(s / wave.length);
    this.peak = Math.max(rms, this.peak * Math.exp(-dt * 0.15), 0.03);     // follows quiet and loud voices
    const band = (lo, hi) => { let t = 0, n = 0; for (let i = Math.floor(lo / hz); i < hi / hz; i++) { t += freq[i]; n++; } return t / n / 255; };
    const low = band(250, 800), high = band(1500, 3500);
    return { loud: rms < 0.004 ? 0 : clamp(rms / this.peak / 0.8), round: clamp((low - high) * 2.2 - 0.25) };   // "oo"/"oh" have little high energy
  }

  update(dt) {
    dt = Math.min(dt, 0.1); this.time += dt; const t = this.time;
    const { loud, round } = this._listen(dt);
    this.level = ease(this.level, loud, loud > this.level ? 28 : 9, dt);
    this.talking = ease(this.talking || 0, loud > 0.05 ? 1 : 0, loud > 0.05 ? 14 : 2.5, dt);
    const L = this.level, talk = this.talking;

    // glow
    const rest = this.state === 'listening' ? 2.6 + 0.7 * Math.sin(t * 4)
      : this.state === 'thinking' ? 1.1 : 1 + 0.25 * Math.sin(t * 1.4);
    let i = 0;
    for (const [name, m] of Object.entries(this.glow)) {
      const [r, v] = GLOW[name];
      const chase = this.state === 'thinking' ? 0.9 * Math.max(0, Math.sin(t * 5 - i * 0.7)) : 0;
      m.emissiveIntensity = r * (rest + chase) * (1 - 0.3 * talk) + v * L; i++;
    }
    if (this.beam) this.beam.opacity = clamp(0.25 + 0.1 * Math.sin(t * 1.4) + 0.75 * L);
    for (const g of this.grid) g.emissiveIntensity = 0.25 + 0.75 * L;

    // mouth
    const M = this.mouth, go = (k, v, r) => { M[k] = ease(M[k], v, r, dt); this.setMorph(k, M[k]); };
    go('jawOpen', 0.5 * L ** 1.2 * (1 - 0.35 * round), 26);
    go('mouthFunnel', 0.6 * round * L, 16);
    go('mouthClose', talk * 0.55 * (1 - clamp(L * 2.2)), 22);
    go('mouthSmile', 0.12 * (1 - talk), 4);
    this.setMorph('browInnerUp', 0.35 * talk * clamp(0.5 + 0.5 * Math.sin(t * 1.3)) + (this.state === 'listening' ? 0.4 : 0));

    // blink
    this.nextBlink -= dt;
    if (this.nextBlink < 0) { this.blink = 0.2; this.nextBlink = 2 + Math.random() * 3.5; }
    this.blink = Math.max(0, this.blink - dt);
    const b = Math.sin((this.blink / 0.2) * Math.PI);
    this.setMorph('eyeBlinkLeft', b); this.setMorph('eyeBlinkRight', b);

    // gaze and head
    this.nextGaze -= dt;
    if (this.nextGaze < 0) {
      this.gazeTo = this.state === 'thinking' ? [0.18, -0.16] : Math.random() < 0.6 ? [0, 0] : [(Math.random() - 0.5) * 0.2, (Math.random() - 0.5) * 0.1];
      this.nextGaze = 0.8 + Math.random() * 2;
    }
    for (const k of [0, 1]) this.gaze[k] = ease(this.gaze[k], this.gazeTo[k], 18, dt);
    for (const e of this.eyes) if (e) { e.rotation.y = this.gaze[0]; e.rotation.x = this.gaze[1]; }
    if (this.head) {
      this.head.rotation.x = 0.012 * Math.sin(t * 0.9) + 0.03 * talk * Math.sin(t * 3.1);
      this.head.rotation.y = 0.035 * Math.sin(t * 0.5) + 0.03 * talk * Math.sin(t * 1.9);
      this.head.rotation.z = 0.012 * Math.sin(t * 0.7) + (this.state === 'listening' ? 0.05 : 0);
    }
  }
}
