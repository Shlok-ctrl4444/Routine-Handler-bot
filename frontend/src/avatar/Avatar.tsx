import { useEffect, useRef, useState } from 'react';
import type { createScene } from './scene';

type Scene = Awaited<ReturnType<typeof createScene>>;

export function Avatar({ state }: { state: 'idle' | 'thinking' }) {
  const host = useRef<HTMLDivElement>(null);
  const [scene, setScene] = useState<Scene | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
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

  return (
    <div className="avatar" ref={host} role="img" aria-label="The assistant's 3D character">
      {!scene && <p>{failed ? 'The character could not load. The chat still works.' : 'Loading the character...'}</p>}
    </div>
  );
}
