import cool from './smoke-cool.webp';
import warm from './smoke-warm.webp';

const layers: { warm?: HTMLElement | null; cool?: HTMLElement | null; glow?: HTMLElement | null } = {};
const still = matchMedia('(prefers-reduced-motion: reduce)');

/** The gallery's light and smoke, behind the whole page. Without the character it stands still. */
export function Room() {
  return (
    <div className="room" aria-hidden="true">
      <div ref={(el) => void (layers.warm = el)} className="smoke warm" style={{ backgroundImage: `url(${warm})` }} />
      <div ref={(el) => void (layers.cool = el)} className="smoke cool" style={{ backgroundImage: `url(${cool})` }} />
      <div ref={(el) => void (layers.glow = el)} className="glow" />
    </div>
  );
}

/** Drifts the smoke, and brightens the glow with the voice. The character calls this as it draws, so the page never draws more often than he does. */
export function moveRoom(now: number, level: number) {
  const t = now / 1000;
  if (layers.glow) {
    layers.glow.style.opacity = (0.45 + 0.55 * level).toFixed(3);
    layers.glow.style.transform = `scale(${(1 + 0.18 * level).toFixed(3)})`;
  }
  if (still.matches) return;
  const drift = (el: HTMLElement | null | undefined, x: number, y: number, size: number) => {
    if (el) el.style.transform = `translate3d(${x.toFixed(2)}%, ${y.toFixed(2)}%, 0) scale(${size.toFixed(4)})`;
  };
  drift(layers.warm, 9 * Math.sin(t / 13), 7 * Math.sin(t / 17 + 1), 1.08 + 0.08 * Math.sin(t / 19));
  drift(layers.cool, 9 * Math.sin(t / 16 + 2), 8 * Math.sin(t / 11), 1.08 + 0.08 * Math.sin(t / 23 + 3));
}
