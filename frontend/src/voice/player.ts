import type { Who } from '../avatar/scene';

const RATE = 24000;

/** Plays the assistant's voice piece by piece, without gaps. */
export class Player {
  readonly context = new AudioContext();
  readonly output = this.context.createGain();
  private sources = new Set<AudioBufferSourceNode>();
  private nextStart = 0;
  private muted = false;
  /** Where new sound goes in: straight out for Kronos, through a few effects for APPOLO. */
  private entry: AudioNode = this.output;
  private machine: AudioNode | null = null;

  constructor(private onPlaying: (playing: boolean) => void) {
    this.output.connect(this.context.destination);
  }

  /** Browsers only allow sound after a click or key press, so call this from one. */
  wake() {
    return this.context.resume();
  }

  /** False until the browser has allowed sound. */
  get awake() {
    return this.context.state === 'running';
  }

  /** A new answer is coming, so let its sound through. */
  expect() {
    this.muted = false;
  }

  /** Whose voice comes next. */
  sound(who: Who) {
    this.entry = who === 'appolo' ? (this.machine ??= robotic(this.context, this.output)) : this.output;
  }

  play(data: ArrayBuffer) {
    if (this.muted) return;
    const samples = Float32Array.from(new Int16Array(data), (v) => v / 32768);
    if (!samples.length) return;
    const buffer = this.context.createBuffer(1, samples.length, RATE);
    buffer.copyToChannel(samples, 0);
    const source = this.context.createBufferSource();
    source.buffer = buffer;
    source.connect(this.entry);
    this.nextStart = Math.max(this.nextStart, this.context.currentTime + 0.05);
    source.start(this.nextStart);
    this.nextStart += buffer.duration;
    this.sources.add(source);
    this.onPlaying(true);
    source.onended = () => {
      if (this.sources.delete(source) && !this.sources.size) this.onPlaying(false);
    };
  }

  /** Goes silent at once, and ignores sound still on its way for the old answer. */
  halt() {
    this.muted = true;
    const sources = [...this.sources];
    this.sources.clear();
    this.nextStart = 0;
    for (const source of sources) source.stop();
    this.onPlaying(false);
  }

  close() {
    this.halt();
    void this.context.close();
  }
}

/** Makes a clear voice sound a little like a machine: a short metallic echo, a slow doubling and a faint hum in its loudness. The words stay easy to follow. */
function robotic(context: AudioContext, output: AudioNode) {
  const gain = (value: number, to?: AudioNode) => {
    const node = context.createGain();
    node.gain.value = value;
    if (to) node.connect(to);
    return node;
  };
  const wave = (hertz: number, depth: number, to: AudioParam) => {
    const oscillator = context.createOscillator();
    oscillator.frequency.value = hertz;
    const amount = context.createGain();
    amount.gain.value = depth;
    oscillator.connect(amount).connect(to);
    oscillator.start();
  };
  const entry = context.createBiquadFilter();
  entry.type = 'highpass';
  entry.frequency.value = 130;
  const together = gain(0.8, output);
  wave(62, 0.1, together.gain);
  entry.connect(gain(0.78, together));
  const echo = context.createDelay(0.05);
  echo.delayTime.value = 0.0068;
  // A loop of sound can't be shorter than 128 samples, which is less than this echo at every usual rate.
  entry.connect(echo).connect(gain(0.38, echo));
  echo.connect(gain(0.26, together));
  const double = context.createDelay(0.05);
  double.delayTime.value = 0.013;
  wave(0.7, 0.0018, double.delayTime);
  entry.connect(double).connect(gain(0.3, together));
  return entry;
}
