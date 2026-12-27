import { useState } from 'react';
import { has, remove, type Kind } from './code';

/** The lock's settings, in My routine. */
export function LockSection({ onLock }: { onLock: (setup: Kind | null) => void }) {
  const [secrets, setSecrets] = useState(() => ({ code: has('code'), pin: has('pin') }));
  const forget = (kind: Kind) => {
    remove(kind);
    setSecrets({ ...secrets, [kind]: false });
  };
  const { code, pin } = secrets;
  return (
    <section>
      <h2>Reactor lock</h2>
      <p className="hint">
        {code && pin
          ? 'Kronos opens with your three marks on the reactor, or with your PIN.'
          : code
            ? 'Kronos opens with your secret code: three marks on the reactor.'
            : pin
              ? 'Kronos opens with a quarter turn and your PIN.'
              : 'Anyone can open Kronos with a quarter turn. Set a secret code (three marks on the reactor, like a safe), a PIN, or both.'}
      </p>
      <div className="actions">
        <button onClick={() => onLock('code')}>{code ? 'Change the code' : 'Set a secret code'}</button>
        {code && <button onClick={() => forget('code')}>Remove the code</button>}
        <button onClick={() => onLock('pin')}>{pin ? 'Change the PIN' : 'Set a PIN'}</button>
        {pin && <button onClick={() => forget('pin')}>Remove the PIN</button>}
        <button onClick={() => onLock(null)}>Lock now</button>
      </div>
    </section>
  );
}
