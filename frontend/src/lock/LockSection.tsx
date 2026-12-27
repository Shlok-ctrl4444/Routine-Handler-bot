import { useState } from 'react';
import { hasCode, removeCode } from './code';

/** The lock's settings, in My routine. */
export function LockSection({ onLock }: { onLock: (setup: boolean) => void }) {
  const [coded, setCoded] = useState(hasCode);
  return (
    <section>
      <h2>Reactor lock</h2>
      <p className="hint">
        {coded
          ? 'Kronos opens with your secret code: three marks on the reactor.'
          : 'Anyone can open Kronos with a quarter turn. With a secret code, only you can: three marks on the reactor, like a safe.'}
      </p>
      <div className="actions">
        <button onClick={() => onLock(true)}>{coded ? 'Change the code' : 'Set a secret code'}</button>
        {coded && (
          <button
            onClick={() => {
              removeCode();
              setCoded(false);
            }}
          >
            Remove the code
          </button>
        )}
        <button onClick={() => onLock(false)}>Lock now</button>
      </div>
    </section>
  );
}
