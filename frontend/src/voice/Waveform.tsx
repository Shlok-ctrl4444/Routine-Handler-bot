import { useEffect, useRef } from 'react';
import { AudioLevels, type Mode } from './levels';
import type { Player } from './player';

const CYAN = [79, 216, 245];
const WHITE = [244, 247, 250];
const GOLD = [240, 184, 74];
const mix = (a: number[], b: number[], k: number) => `rgb(${a.map((v, i) => Math.round(v + (b[i] - v) * k)).join(' ')})`;
/** As often as the character is drawn. */
const FRAME_MS = 1000 / 30;

/** Bars that follow the voice while it speaks, and move by themselves while it listens or thinks. */
export function Waveform({ mode, player }: { mode: Mode; player: Player | null }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const levels = useRef(new AudioLevels());
  levels.current.mode = mode;
  useEffect(() => {
    if (!player) return;
    const audio = levels.current;
    audio.connect(player.context, player.output);
    return () => audio.disconnect();
  }, [player]);

  useEffect(() => {
    const c = canvas.current!;
    const g = c.getContext('2d')!;
    const calm = matchMedia('(prefers-reduced-motion: reduce)');
    const audio = levels.current;
    let frame = 0;
    let last = 0;
    const draw = (now: number) => {
      frame = requestAnimationFrame(draw);
      if (now - last < (calm.matches ? 500 : FRAME_MS - 4) || !c.clientWidth) return;
      // At rest there is nothing to redraw.
      if (last && audio.mode === 'idle' && audio.level < 0.08 && c.dataset.still === `${c.clientWidth}`) return;
      last = now;
      const sharp = Math.min(devicePixelRatio, 2);
      const [w, h] = [c.clientWidth, c.clientHeight];
      if (c.width !== Math.round(w * sharp) || c.height !== Math.round(h * sharp)) {
        c.width = Math.round(w * sharp);
        c.height = Math.round(h * sharp);
      }
      g.setTransform(sharp, 0, 0, sharp, 0, 0);
      audio.update(now);
      g.clearRect(0, 0, w, h);
      const n = audio.bars.length;
      const step = w / n;
      const thick = Math.max(2, step * 0.42);
      for (let i = 0; i < n; i++) {
        const x = i / (n - 1);
        const tall = Math.max(thick, audio.bars[i] * h);
        g.fillStyle = x < 0.5 ? mix(CYAN, WHITE, (x / 0.5) ** 2.2) : mix(GOLD, WHITE, ((1 - x) / 0.5) ** 2.2);
        g.beginPath();
        g.roundRect(i * step + (step - thick) / 2, (h - tall) / 2, thick, tall, thick / 2);
        g.fill();
      }
      c.dataset.still = audio.mode === 'idle' && Math.max(...audio.bars) < 0.035 ? `${w}` : '';
    };
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, []);
  return <canvas ref={canvas} aria-hidden="true" />;
}
