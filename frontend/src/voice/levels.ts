export type Mode = 'idle' | 'listening' | 'thinking' | 'speaking';

const clamp = (x: number) => Math.min(1, Math.max(0, x));

/** The bars of the waveform. They follow the connected sound in the `speaking` mode; in the others the movement is made up, because the microphone's sound never reaches the page on a phone. */
export class AudioLevels {
  readonly bars = new Float32Array(47);
  /** Overall loudness, 0 to 1. */
  level = 0;
  mode: Mode = 'idle';
  private input: { analyser: AnalyserNode; node: AudioNode; bins: Uint8Array<ArrayBuffer>; hz: number } | null = null;
  private last = 0;

  connect(ctx: AudioContext, node: AudioNode) {
    this.disconnect();
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 2048; analyser.smoothingTimeConstant = 0.6;
    node.connect(analyser);
    this.input = { analyser, node, bins: new Uint8Array(analyser.frequencyBinCount), hz: ctx.sampleRate / analyser.fftSize };
  }
  disconnect() {
    if (this.input) try { this.input.node.disconnect(this.input.analyser); } catch { /* already gone */ }
    this.input = null;
  }

  update(now: number) {
    if (now <= this.last) return;
    const dt = Math.min(0.1, (now - this.last) / 1000); this.last = now;
    const n = this.bars.length, mid = (n - 1) / 2, t = now / 1000;
    const input = this.mode === 'speaking' ? this.input : null;
    input?.analyser.getByteFrequencyData(input.bins);
    let sum = 0;
    for (let i = 0; i < n; i++) {
      const d = Math.abs(i - mid) / mid;                       // low sounds in the middle, high ones at the ends
      const to = input ? this.heard(d) : this.simulated(i, d, t);
      this.bars[i] += (to - this.bars[i]) * (1 - Math.exp(-(to > this.bars[i] ? 24 : 9) * dt));
      sum += this.bars[i];
    }
    this.level = clamp((sum / n) * 2.4);
  }
  private heard(d: number) {
    const { bins, hz } = this.input!;
    const at = 110 * Math.pow(45, d), from = Math.floor(at / hz), to = Math.max(from + 1, Math.ceil((at * 1.18) / hz));
    let s = 0; for (let k = from; k < to; k++) s += bins[k] ?? 0;
    return clamp((s / (to - from) / 255) * 1.15);
  }
  private simulated(i: number, d: number, t: number) {
    if (this.mode === 'idle') return 0.03;
    if (this.mode === 'thinking') return 0.06 + 0.16 * Math.max(0, Math.sin(t * 5 - i * 0.35)) ** 4;
    const syllable = 0.35 + 0.65 * Math.abs(Math.sin(t * 4.6) * Math.sin(t * 1.7 + 0.6));
    const grain = 0.5 + 0.5 * Math.sin(i * 2.4 + t * 9) * Math.cos(i * 1.3 - t * 6.2);
    return clamp((0.12 + 0.95 * grain * syllable) * (1 - 0.72 * d * d) * (this.mode === 'listening' ? 0.6 : 1));
  }
}
