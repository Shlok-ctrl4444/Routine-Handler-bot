import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';
import type { Scene } from '../avatar/scene';
import { hasCode, MARKS, saveCode, STEP, tryCode, waiting } from './code';

type Props = {
  scene: Scene | null;
  /** Choosing a new code instead of opening. */
  setup: boolean;
  onSetup: (on: boolean) => void;
  onOpen: () => void;
};

const nearest = (angle: number) => Math.round(angle / STEP) * STEP;
const onScale = (angle: number) => ((nearest(angle) % 360) + 360) % 360;
/** Without a code, turning it this far opens it. */
const ENOUGH = 90;

/** The lock screen: the reactor is turned like the dial of a safe. Letting go at a mark enters it. */
export function Lock({ scene, setup, onSetup, onOpen }: Props) {
  const [coded] = useState(hasCode);
  const [angle, setAngle] = useState(0);
  const [entered, setEntered] = useState<number[]>([]);
  const [first, setFirst] = useState<number[] | null>(null);
  const [note, setNote] = useState('');
  const [wait, setWait] = useState(waiting);
  const [done, setDone] = useState(false);
  const area = useRef<HTMLDivElement>(null);
  const turn = useRef({ angle: 0, from: null as number | null, start: 0, far: 0, busy: false });
  const free = !coded && !setup;

  useEffect(() => {
    if (!wait) return;
    const timer = setInterval(() => setWait(waiting()), 500);
    return () => clearInterval(timer);
  }, [wait]);

  useEffect(() => {
    if (scene) scene.reactor.angle = 0; // choosing a code starts from the top again
  }, [scene]);

  const show = (to: number, drive: number) => {
    turn.current.angle = to;
    if (nearest(to) !== nearest(angle)) navigator.vibrate?.(8);
    setAngle(to);
    if (scene) {
      scene.reactor.angle = to;
      scene.reactor.drive = drive;
    }
  };
  const reset = (text = '') => {
    setEntered([]);
    setNote(text);
  };
  const open = () => {
    setDone(true);
    onOpen();
  };
  const enter = async () => {
    const all = [...entered, onScale(turn.current.angle)];
    setNote('');
    setEntered(all);
    if (all.length < MARKS) return;
    turn.current.busy = true;
    if (setup) {
      if (!first) {
        setFirst(all);
        reset();
      } else if (first.join() === all.join()) {
        await saveCode(all);
        open();
      } else {
        setFirst(null);
        reset('Those were different. Choose again.');
      }
    } else if (await tryCode(all)) open();
    else {
      reset("That isn't the code. Try again.");
      setWait(waiting());
    }
    turn.current.busy = false;
  };

  const direction = (e: PointerEvent) => {
    if (scene) return scene.angleAt(e.clientX, e.clientY);
    const box = area.current!.getBoundingClientRect();
    return (Math.atan2(e.clientX - box.left - box.width / 2, box.top + box.height * 0.42 - e.clientY) * 180) / Math.PI;
  };
  const blocked = done || (!free && !setup && wait > 0);
  const down = (e: PointerEvent) => {
    if (blocked || turn.current.busy || (e.target as HTMLElement).closest('button')) return;
    const at = direction(e);
    if (at === null) return;
    area.current!.setPointerCapture(e.pointerId);
    Object.assign(turn.current, { from: at, start: turn.current.angle, far: 0 });
    show(turn.current.angle, 1);
  };
  const move = (e: PointerEvent) => {
    const t = turn.current;
    if (t.from === null) return;
    const at = direction(e);
    if (at === null) return;
    // The short way round, so passing the top does not jump.
    const by = ((at - t.from + 540) % 360) - 180;
    t.from = at;
    show(t.angle + by, 1);
    t.far = Math.max(t.far, Math.abs(t.angle - t.start));
    if (free && t.far >= ENOUGH) {
      t.from = null;
      open();
    }
  };
  const up = () => {
    const t = turn.current;
    if (t.from === null) return;
    t.from = null;
    show(free ? t.angle : nearest(t.angle), 0);
    if (!free && t.far >= STEP / 2) void enter();
  };
  const onKeyDown = (e: KeyboardEvent) => {
    if (blocked || turn.current.busy || (e.target as HTMLElement).closest('button')) return;
    const by = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 }[e.key];
    if (by) {
      e.preventDefault();
      show(nearest(turn.current.angle) + by * STEP, 1);
      if (free && Math.abs(turn.current.angle) >= ENOUGH) open();
    } else if (e.key === 'Enter' && !free) {
      show(turn.current.angle, 0);
      void enter();
    }
  };

  const title = done ? 'Opening' : setup ? (first ? 'Turn to them again' : 'Choose your code') : free ? 'Rotate to open' : 'Turn to your code';
  const hint = done
    ? 'Kronos is waking up.'
    : blocked
      ? `Too many wrong tries. Wait ${wait} seconds.`
      : note || (setup ? (first ? 'Repeat the three marks to save the code.' : 'Turn to a mark and let go, three times.') : free ? 'Drag the ring a quarter turn.' : 'Let go at each of your three marks.');
  return (
    <div
      className={done ? 'lock done' : 'lock'}
      ref={area}
      onPointerDown={down}
      onPointerMove={move}
      onPointerUp={up}
      onPointerCancel={up}
      onKeyDown={onKeyDown}
    >
      <header>
        <div>
          <h1>Kronos</h1>
          <p className={done ? 'mood live' : 'mood'}>{done ? 'Unlocked' : setup ? 'New code' : 'Locked'}</p>
        </div>
      </header>
      <div
        className="turner"
        tabIndex={0}
        role="slider"
        aria-label={free ? 'Reactor. Turn it with the arrow keys to open.' : 'Reactor. Turn it with the arrow keys, and press Enter at each mark.'}
        aria-valuemin={0}
        aria-valuemax={359}
        aria-valuenow={onScale(angle)}
        aria-valuetext={`${onScale(angle)} degrees`}
      />
      <section>
        <output aria-hidden="true">{onScale(angle)}°</output>
        <h2>{title}</h2>
        <p role="status">{hint}</p>
        {!free && (
          <div className="marks" role="img" aria-label={`${entered.length} of ${MARKS} entered`}>
            {Array.from({ length: MARKS }, (_, i) => (
              <i key={i} className={done || i < entered.length ? 'on' : ''} />
            ))}
          </div>
        )}
        <div className="actions">
          {!done && !free && entered.length > 0 && <button onClick={() => reset()}>Start again</button>}
          {!done && free && <button onClick={() => onSetup(true)}>Set a secret code</button>}
          {!done && setup && !entered.length && <button onClick={() => { setFirst(null); onSetup(false); }}>Cancel</button>}
        </div>
      </section>
    </div>
  );
}
