import { useState } from 'react';
import { usePhone } from '../phone/phone';
import { has, remove, type Kind } from './code';

/** The lock's settings, in My routine. */
export function LockSection({ onLock }: { onLock: (setup: Kind | null) => void }) {
  const [secrets, setSecrets] = useState(() => ({ code: has('code'), pin: has('pin') }));
  const deviceLock = !!usePhone()?.secure;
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
          ? 'Kronos opens with one turn to your mark, or with your PIN.'
          : code
            ? 'Kronos opens with one turn of the reactor to your mark.'
            : pin
              ? 'Kronos opens with a quarter turn and your PIN.'
              : 'Anyone can open Kronos with a quarter turn. Set a secret code (the mark to turn it to), a PIN, or both.'}
        {code && ' There are only 11 marks to try, so a PIN keeps people out better.'}
        {(code || pin) && deviceLock && " If you forget it, your phone's own fingerprint or screen lock opens it too."}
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
