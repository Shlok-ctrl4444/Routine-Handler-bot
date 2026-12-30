import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';
import type { Scene } from '../avatar/scene';
import { onUnlocked, phone, usePhone } from '../phone/phone';
import { attempt, has, isSecret, LENGTH, lengthOf, save, STEP, waiting, type Kind } from './code';

type Props = {
  scene: Scene | null;
  /** Choosing a new code or PIN instead of opening. */
  setup: Kind | null;
  onSetup: (kind: Kind | null) => void;
  onOpen: () => void;
};

const nearest = (angle: number) => Math.round(angle / STEP) * STEP;
const onScale = (angle: number) => ((nearest(angle) % 360) + 360) % 360;
/** Without a code, turning it this far opens it, or brings up the PIN. */
const ENOUGH = 90;
const KEYS = ['1', '2', '3', '4', '5', '6', '7', '8', '9', '', '0', 'back'];

/** The lock screen: the reactor is turned like the dial of a safe. Letting go at a mark enters it. A PIN is typed instead. */
export function Lock({ scene, setup, onSetup, onOpen }: Props) {
  const [secrets] = useState(() => ({ code: has('code'), pin: has('pin') }));
  const [pad, setPad] = useState(setup === 'pin');
  const [angle, setAngle] = useState(0);
  const [entered, setEntered] = useState<number[]>([]);
  const [first, setFirst] = useState<number[] | null>(null);
  const [note, setNote] = useState('');
  const [wait, setWait] = useState(waiting);
  const [done, setDone] = useState(false);
  const area = useRef<HTMLDivElement>(null);
  const turn = useRef({ angle: 0, from: null as number | null, start: 0, far: 0 });
  const typed = useRef<number[]>([]);
  const busy = useRef(false);
  const calm = useRef(0);
  const deviceLock = !!usePhone()?.secure;
  const kind: Kind = pad ? 'pin' : 'code';
  const [oldCode] = useState(() => !setup && lengthOf('code') > LENGTH.code);
  const length = setup ? LENGTH[kind] : lengthOf(kind);
  /** A turn is all it takes: to open it, or to get to the PIN. */
  const free = !pad && !setup && !secrets.code;
  const secret = secrets.code || secrets.pin;

  useEffect(() => {
    if (!wait) return;
    const timer = setInterval(() => setWait(waiting()), 500);
    return () => clearInterval(timer);
  }, [wait]);
  useEffect(() => {
    if (scene) scene.reactor.angle = 0; // choosing a code starts from the top again
  }, [scene]);
  useEffect(() => scene?.setTyping(pad), [scene, pad]);
  useEffect(() => () => clearTimeout(calm.current), []);
  useEffect(() => {
    if (pad) area.current?.querySelector<HTMLElement>('.pad')?.focus();
  }, [pad]);

  const show = (to: number, drive: number) => {
    turn.current.angle = to;
    if (nearest(to) !== nearest(angle)) navigator.vibrate?.(8);
    setAngle(to);
    if (scene) {
      scene.reactor.angle = to;
      scene.reactor.drive = drive;
    }
  };
  /** Back to the top, the short way, so every try is the same turn. */
  const back = () => show(Math.round(turn.current.angle / 360) * 360, 0);
  const reset = (text = '') => {
    typed.current = [];
    setEntered([]);
    setNote(text);
  };
  const open = () => {
    clearTimeout(calm.current);
    setDone(true);
    onOpen();
  };
  useEffect(() => onUnlocked(open));

  const enter = async (value: number) => {
    const all = [...typed.current, value];
    typed.current = all;
    setNote('');
    setEntered(all);
    if (all.length < length) return;
    busy.current = true;
    if (setup) {
      if (!first) {
        setFirst(all);
        reset();
        if (!pad) back();
      } else if (first.join() === all.join()) {
        await save(kind, all);
        open();
      } else {
        setFirst(null);
        reset('Those were different. Choose again.');
        if (!pad) back();
      }
    } else if (await attempt(kind, all)) open();
    else {
      reset(pad ? "That isn't the PIN. Try again." : "That isn't the code. Try again.");
      if (!pad) back();
      setWait(waiting());
    }
    busy.current = false;
  };

  const blocked = done || (secret && !setup && wait > 0);
  /** Each digit turns the reactor one mark and makes it glow. */
  const press = (key: string) => {
    if (blocked || busy.current) return;
    if (key === 'back') {
      typed.current = typed.current.slice(0, -1);
      return setEntered(typed.current);
    }
    show(turn.current.angle + STEP, 1);
    clearTimeout(calm.current);
    calm.current = window.setTimeout(() => scene && (scene.reactor.drive = 0), 350);
    void enter(Number(key));
  };
  const turnedEnough = () => {
    if (!secrets.pin) return open();
    if (scene) scene.reactor.drive = 0;
    setPad(true);
  };

  const direction = (e: PointerEvent) => {
    if (scene) return scene.angleAt(e.clientX, e.clientY);
    const box = area.current!.getBoundingClientRect();
    return (Math.atan2(e.clientX - box.left - box.width / 2, box.top + box.height * 0.42 - e.clientY) * 180) / Math.PI;
  };
  const down = (e: PointerEvent) => {
    if (pad || blocked || busy.current || (e.target as HTMLElement).closest('button')) return;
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
      turnedEnough();
    }
  };
  /** Enters the mark it is at. The top is where it starts, so one turn that ends there doesn't count. */
  const letGo = () => {
    const at = onScale(turn.current.angle);
    if (at || length > 1) void enter(at);
    else setNote(setup ? 'Choose another mark than the top.' : '');
  };
  const up = () => {
    const t = turn.current;
    if (t.from === null) return;
    t.from = null;
    show(free ? t.angle : nearest(t.angle), 0);
    if (!free && t.far >= STEP / 2) letGo();
  };
  const onKeyDown = (e: KeyboardEvent) => {
    if (blocked || busy.current) return;
    if (pad) {
      if (/^\d$/.test(e.key)) press(e.key);
      else if (e.key === 'Backspace') press('back');
      return;
    }
    if ((e.target as HTMLElement).closest('button')) return;
    const by = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 }[e.key];
    if (by) {
      e.preventDefault();
      show(nearest(turn.current.angle) + by * STEP, 1);
      if (free && Math.abs(turn.current.angle) >= ENOUGH) turnedEnough();
    } else if (e.key === 'Enter' && !free) {
      show(turn.current.angle, 0);
      letGo();
    }
  };

  const title = done
    ? 'Opening'
    : setup
      ? first
        ? pad ? 'Type it again' : 'Turn to it again'
        : pad ? 'Choose a PIN' : 'Choose your code'
      : pad ? 'Enter your PIN' : free ? 'Rotate to open' : 'Turn to your code';
  const hint = done
    ? 'Kronos is waking up.'
    : blocked
      ? `Too many wrong tries. Wait ${wait} seconds.`
      : note ||
        (pad
          ? setup ? (first ? 'Repeat the PIN to save it.' : 'Four digits.') : ''
          : setup
            ? first ? 'Repeat it once to save it.' : 'Turn to a mark and let go.'
            : free ? 'Drag the ring a quarter turn.' : oldCode ? 'Enter your three marks one last time. After this, the first one is enough.' : 'Let go at your mark.');
  const swap = (to: boolean) => {
    reset();
    setPad(to);
  };
  return (
    <div
      className={`lock${done ? ' done' : ''}${pad ? ' typing' : ''}${scene ? '' : ' bare'}`}
      ref={area}
      onPointerDown={down}
      onPointerMove={move}
      onPointerUp={up}
      onPointerCancel={up}
      onKeyDown={onKeyDown}
    >
      <header>
        <div>
          <h1>KRONOS <b>APOLLO</b></h1>
          <p className={done ? 'mood live' : 'mood'}>{done ? 'Unlocked' : setup ? (pad ? 'New PIN' : 'New code') : 'Locked'}</p>
        </div>
      </header>
      {!pad && (
        <div
          className="turner"
          tabIndex={0}
          role="slider"
          aria-label={free ? 'Reactor. Turn it with the arrow keys to open.' : 'Reactor. Turn it with the arrow keys, and press Enter at your mark.'}
          aria-valuemin={0}
          aria-valuemax={359}
          aria-valuenow={onScale(angle)}
          aria-valuetext={`${onScale(angle)} degrees`}
        />
      )}
      <section>
        {!pad && <output aria-hidden="true">{onScale(angle)}°</output>}
        <h2>{title}</h2>
        <p role="status">{hint}</p>
        {!free && length > 1 && (
          <div className="marks" role="img" aria-label={`${entered.length} of ${length} entered`}>
            {Array.from({ length }, (_, i) => (
              <i key={i} className={done || i < entered.length ? 'on' : ''} />
            ))}
          </div>
        )}
        {pad && (
          <div className="pad" tabIndex={-1} role="group" aria-label="PIN">
            {KEYS.map((key, i) =>
              key ? (
                <button key={i} disabled={blocked} aria-label={key === 'back' ? 'Delete' : key} onClick={() => press(key)}>
                  {key === 'back' ? '⌫' : key}
                </button>
              ) : (
                <span key={i} />
              ),
            )}
          </div>
        )}
        <div className="actions">
          {!done && !pad && !free && entered.length > 0 && <button onClick={() => reset()}>Start again</button>}
          {!done && !setup && !secret && (
            <>
              <button onClick={() => onSetup('code')}>Set a secret code</button>
              <button onClick={() => onSetup('pin')}>Set a PIN</button>
            </>
          )}
          {!done && !setup && secrets.pin && !pad && <button onClick={() => swap(true)}>Use PIN</button>}
          {!done && !setup && secrets.code && pad && <button onClick={() => swap(false)}>Turn the reactor</button>}
          {!done && !setup && secret && deviceLock && <button onClick={() => phone!.ask('unlock')}>Use phone lock</button>}
          {!done && setup && <button onClick={() => onSetup(null)}>Cancel</button>}
        </div>
      </section>
    </div>
  );
}

/** How long the phone app may be out of sight before it locks again. */
const AWAY_MS = 60_000;

/** On the phone the page stays alive in the background, so it has to lock itself. */
export function useLockWhenAway(lock: () => void) {
  const latest = useRef(lock);
  latest.current = lock;
  useEffect(() => {
    if (!phone) return;
    let since = 0;
    const seen = () => {
      if (document.hidden) since = Date.now();
      else if (since && Date.now() - since > AWAY_MS && isSecret()) latest.current();
    };
    document.addEventListener('visibilitychange', seen);
    return () => document.removeEventListener('visibilitychange', seen);
  }, []);
}
