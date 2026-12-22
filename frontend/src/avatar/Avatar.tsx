import { useEffect, useRef, useState } from 'react';
import type { AvatarController } from '../../../avatar/avatar-controller.js';
import type { Character } from '../routine/types';
import type { Player } from '../voice/player';
import type { createScene } from './scene';

type Scene = ReturnType<typeof createScene>;

type Props = {
  /** Null until the server has said who was chosen last. */
  character: Character | null;
  onSwitch: (to: Character) => void;
  connected: boolean;
  state: 'idle' | 'listening' | 'thinking';
  player: Player | null;
};

export function Avatar({ character, onSwitch, connected, state, player }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const [scene, setScene] = useState<Scene | null>(null);
  const [avatar, setAvatar] = useState<AvatarController | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let closed = false;
    let made: Scene | undefined;
    // Loaded separately, so the chat is usable before the 3D code and model arrive.
    import('./scene')
      .then(({ createScene }) => {
        if (!closed) setScene((made = createScene(host.current!)));
      })
      .catch(() => !closed && setFailed(true));
    return () => {
      closed = true;
      made?.dispose();
    };
  }, []);

  useEffect(() => {
    if (!scene || !character) return;
    let current = true;
    setAvatar(null);
    setFailed(false);
    scene.show(character).then(
      (shown) => current && setAvatar(shown),
      () => current && setFailed(true),
    );
    return () => {
      current = false;
    };
  }, [scene, character]);

  useEffect(() => avatar?.setState(state), [avatar, state]);
  // The mouth and lights follow whatever the player is playing.
  useEffect(() => {
    if (!avatar || !player) return;
    avatar.connect(player.context, player.output);
    return () => avatar.disconnect();
  }, [avatar, player]);

  const other = character === 'man' ? 'woman' : 'man';
  return (
    <div className="avatar">
      <div ref={host} className="stage" role="img" aria-label={`The assistant's 3D character: a ${character ?? 'person'}`} />
      {!avatar && <p>{failed ? 'The character could not load. The chat still works.' : 'Loading the character...'}</p>}
      {character && (
        <button className="mode" disabled={!connected} onClick={() => onSwitch(other)}>
          Switch to {other === 'man' ? 'blue' : 'pink'} mode
        </button>
      )}
    </div>
  );
}
