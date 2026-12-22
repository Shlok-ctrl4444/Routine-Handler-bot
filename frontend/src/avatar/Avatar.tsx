import { useEffect, useRef, useState } from 'react';
import { isPlain } from '../phone/phone';
import type { Player } from '../voice/player';
import type { createScene } from './scene';

type Scene = Awaited<ReturnType<typeof createScene>>;

type Props = { state: 'idle' | 'listening' | 'thinking'; player: Player | null };

export function Avatar({ state, player }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const [scene, setScene] = useState<Scene | null>(null);
  const [failed, setFailed] = useState(isPlain);

  useEffect(() => {
    if (isPlain) return;
    let closed = false;
    let made: Scene | undefined;
    // Loaded separately, so the chat is usable before the 3D code and model arrive.
    import('./scene')
      .then(({ createScene }) => createScene(host.current!))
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

  useEffect(() => scene?.avatar.setState(state), [scene, state]);
  // The mouth and lights follow whatever the player is playing.
  useEffect(() => {
    if (!scene || !player) return;
    scene.avatar.connect(player.context, player.output);
    return () => scene.avatar.disconnect();
  }, [scene, player]);

  return (
    <div className="avatar" ref={host} role="img" aria-label="Kronos, the 3D character">
      {!scene && <p>{failed ? 'The character could not load. The chat still works.' : 'Loading the character...'}</p>}
    </div>
  );
}
