const layers: { glow?: HTMLElement | null } = {};

/** The technical drawing behind the whole page: a grid, a glow and measuring arcs at the sides. It costs nothing while it stands still. */
export function Room() {
  return (
    <div className="room" aria-hidden="true">
      <div className="grid" />
      <div ref={(el) => void (layers.glow = el)} className="glow" />
      <svg className="gauge" viewBox="0 0 100 600" fill="none" stroke="currentColor">
        <path d="M70 20Q10 300 70 580" strokeWidth="1.5" strokeDasharray="240 26" />
        <path d="M88 70Q38 300 88 530" strokeWidth="7" strokeDasharray="1 7" />
        <path d="M80 72Q30 300 80 528" />
      </svg>
      <svg className="gauge right" viewBox="0 0 100 600" fill="none" stroke="currentColor">
        <path d="M70 20Q10 300 70 580" strokeWidth="1.5" strokeDasharray="240 26" />
        <path d="M88 70Q38 300 88 530" strokeWidth="7" strokeDasharray="1 7" />
        <path d="M80 72Q30 300 80 528" />
      </svg>
    </div>
  );
}

/** Brightens the glow with the voice, or while the reactor is turned. The scene calls this as it draws, so the page never draws more often than that. */
export function moveRoom(level: number) {
  if (!layers.glow) return;
  layers.glow.style.opacity = (0.45 + 0.55 * level).toFixed(3);
  layers.glow.style.transform = `scale(${(1 + 0.18 * level).toFixed(3)})`;
}
