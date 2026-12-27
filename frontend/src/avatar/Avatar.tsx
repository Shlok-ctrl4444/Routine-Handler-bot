import { useEffect, useRef, useState } from 'react';
import { isPlain } from '../phone/phone';
import type { Player } from '../voice/player';
import type { Scene } from './scene';

type Props = { state: 'idle' | 'listening' | 'thinking'; player: Player | null; locked?: boolean; onScene?: (scene: Scene | null) => void };

export function Avatar({ state, player, locked = false, onScene }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const [scene, setScene] = useState<Scene | null>(null);
  const [here, setHere] = useState(false);
  const [failed, setFailed] = useState(isPlain);

  useEffect(() => {
    if (isPlain) return;
    let closed = false;
    let made: Scene | undefined;
    // Loaded separately, so the chat is usable before the 3D code and model arrive.
    import('./scene')
      .then(({ createScene }) => createScene(host.current!, locked))
      .then((s) => {
        if (closed) return s.dispose();
        made = s;
        setScene(s);
        return s.arrived.then(() => !closed && setHere(true));
      })
      .catch(() => !closed && setFailed(true));
    return () => {
      closed = true;
      made?.dispose();
    };
  }, []);

  useEffect(() => onScene?.(scene), [onScene, scene]);
  useEffect(() => scene?.setState(state), [scene, state]);
  // The mouth and lights follow whatever the player is playing.
  useEffect(() => {
    if (!scene || !player) return;
    scene.connect(player.context, player.output);
    return () => scene.disconnect();
  }, [scene, player]);

  return (
    <div className="avatar" ref={host} role="img" aria-label="Kronos, the 3D character">
      {!here && !locked && <p>{failed ? 'The character could not load. The chat still works.' : 'Loading the character...'}</p>}
    </div>
  );
}
