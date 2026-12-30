import { useEffect, useRef, useState } from 'react';
import { isPlain } from '../phone/phone';
import type { Player } from '../voice/player';
import type { BrainState } from './brain';
import type { Scene, Who } from './scene';

type Props = { state: BrainState; who?: Who; player: Player | null; locked?: boolean; onScene?: (scene: Scene | null) => void };

export function Avatar({ state, who = 'kronos', player, locked = false, onScene }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const [scene, setScene] = useState<Scene | null>(null);
  const [here, setHere] = useState(false);
  const [failed, setFailed] = useState(isPlain);
  const first = useRef(who);

  useEffect(() => {
    if (isPlain) return;
    let closed = false;
    let made: Scene | undefined;
    // Loaded separately, so the chat is usable before the 3D code and model arrive.
    import('./scene')
      .then(({ createScene }) => createScene(host.current!, locked, first.current))
      .then((s) => {
        if (closed) return s.dispose();
        made = s;
        setScene(s);
      })
      .catch(() => !closed && setFailed(true));
    return () => {
      closed = true;
      made?.dispose();
    };
  }, []);

  useEffect(() => onScene?.(scene), [onScene, scene]);
  useEffect(() => scene?.setState(state), [scene, state]);
  useEffect(() => {
    if (!scene) return;
    let left = false;
    setHere(false);
    setFailed(false);
    scene.setCompanion(who).then(
      () => !left && setHere(true),
      () => !left && setFailed(true),
    );
    return () => void (left = true);
  }, [scene, who]);
  // The mouth and lights follow whatever the player is playing.
  useEffect(() => {
    if (!scene || !player) return;
    scene.connect(player.context, player.output);
    return () => scene.disconnect();
  }, [scene, player]);

  return (
    <div className="avatar" ref={host} role="img" aria-label={who === 'appolo' ? 'APPOLO, a 3D human brain' : 'Kronos, the 3D character'}>
      {!here && !locked && <p>{failed ? 'The character could not load. The chat still works.' : 'Loading the character...'}</p>}
    </div>
  );
}
