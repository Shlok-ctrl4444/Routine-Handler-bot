const RATE = 24000;

/** Plays the assistant's voice piece by piece, without gaps. */
export class Player {
  readonly context = new AudioContext();
  readonly output = this.context.createGain();
  private sources = new Set<AudioBufferSourceNode>();
  private nextStart = 0;
  private muted = false;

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

  play(data: ArrayBuffer) {
    if (this.muted) return;
    const samples = Float32Array.from(new Int16Array(data), (v) => v / 32768);
    if (!samples.length) return;
    const buffer = this.context.createBuffer(1, samples.length, RATE);
    buffer.copyToChannel(samples, 0);
    const source = this.context.createBufferSource();
    source.buffer = buffer;
    source.connect(this.output);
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
