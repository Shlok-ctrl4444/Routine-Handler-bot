import { useEffect, useRef, useState } from 'react';
import { isPlain, isPopup, phone } from '../phone/phone';
import type { Player } from '../voice/player';
import type { BrainState } from './brain';
import type { Scene, Who } from './scene';

type Props = { state: BrainState; who?: Who; player: Player | null; locked?: boolean; onScene?: (scene: Scene | null) => void };

/** Waits before each new try, when he could not be loaded. */
const TRY_AGAIN_MS = [1500, 6000];
/** Out of sight for this long, the phone app gives his memory back, so Android has no reason to stop the page. */
const LET_GO_MS = 5000;

/** Whether he should be in memory: always on the laptop, and while the page can be seen on the phone. */
function useWanted() {
  const [wanted, setWanted] = useState(!phone || !document.hidden);
  useEffect(() => {
    if (!phone) return;
    let timer = 0;
    const seen = () => {
      clearTimeout(timer);
      if (document.hidden) timer = window.setTimeout(() => setWanted(false), LET_GO_MS);
      else setWanted(true);
    };
    document.addEventListener('visibilitychange', seen);
    return () => {
      clearTimeout(timer);
      document.removeEventListener('visibilitychange', seen);
    };
  }, []);
  return wanted;
}

export function Avatar({ state, who = 'kronos', player, locked = false, onScene }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const [scene, setScene] = useState<Scene | null>(null);
  const [here, setHere] = useState(false);
  const [failed, setFailed] = useState(isPlain);
  const [round, setRound] = useState(0);
  const tries = useRef(0);
  const lockedNow = useRef(locked);
  lockedNow.current = locked;
  const whoNow = useRef(who);
  whoNow.current = who;
  const lost = useRef<(error: unknown) => void>(() => {});
  const wanted = useWanted();

  useEffect(() => {
    if (isPlain || !wanted) return;
    let closed = false;
    let made: Scene | undefined;
    let timer = 0;
    const failedOnce = (error: unknown) => {
      if (closed || timer) return;
      console.error('The character stopped:', error);
      const wait = TRY_AGAIN_MS[tries.current++];
      if (wait) timer = window.setTimeout(() => setRound((n) => n + 1), wait);
      else setFailed(true);
    };
    lost.current = failedOnce;
    // Loaded separately, so the chat is usable before the 3D code and model arrive.
    import('./scene')
      .then(({ createScene }) => createScene(host.current!, lockedNow.current, failedOnce, whoNow.current))
      .then((s) => {
        if (closed) return s.dispose();
        made = s;
        setScene(s);
      })
      .catch(failedOnce);
    return () => {
      closed = true;
      clearTimeout(timer);
      made?.dispose();
      setScene(null);
      setHere(false);
    };
  }, [wanted, round]);

  useEffect(() => onScene?.(scene), [onScene, scene]);
  useEffect(() => scene?.setState(state), [scene, state]);
  useEffect(() => scene?.setLocked(locked), [scene, locked]);
  useEffect(() => {
    if (!scene) return;
    let left = false;
    setHere(false);
    scene.setCompanion(who).then(
      () => {
        if (left) return;
        tries.current = 0;
        setHere(true);
      },
      (error) => !left && lost.current(error),
    );
    return () => void (left = true);
  }, [scene, who]);
  // The mouth and lights follow whatever the player is playing.
  useEffect(() => {
    if (!scene || !player) return;
    scene.connect(player.context, player.output);
    return () => scene.disconnect();
  }, [scene, player]);

  const again = () => {
    // The app left him out of this page, so it has to open a new one.
    if (isPlain) return phone!.ask('character');
    tries.current = 0;
    setFailed(false);
    setRound((n) => n + 1);
  };
  return (
    <div className="avatar" ref={host} role="img" aria-label={who === 'appolo' ? 'APPOLO, a 3D human brain' : 'Kronos, the 3D character'}>
      {!here && !locked && (
        <div className="missing">
          <p>{failed ? 'The character could not load. The chat still works.' : 'Loading the character...'}</p>
          {failed && !isPopup && <button onClick={again}>Try again</button>}
        </div>
      )}
    </div>
  );
}
