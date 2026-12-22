import { useEffect, useState } from 'react';
import type { Player } from './player';

/** Browsers block sound until the first click, so a reminder on a fresh page would be silent without this. */
export function SoundPrompt({ player }: { player: Player }) {
  const [awake, setAwake] = useState(player.awake);

  useEffect(() => {
    const update = () => setAwake(player.awake);
    const wake = () => void player.wake();
    player.context.addEventListener('statechange', update);
    addEventListener('pointerdown', wake);
    addEventListener('keydown', wake);
    update();
    return () => {
      player.context.removeEventListener('statechange', update);
      removeEventListener('pointerdown', wake);
      removeEventListener('keydown', wake);
    };
  }, [player]);

  if (awake) return null;
  return (
    <button className="send" onClick={() => void player.wake()}>
      Turn on sound, so I can speak your reminders
    </button>
  );
}
