import { Icon } from '../chat/Icon';
import { phone } from './phone';

/** What Kronos says after he switched the light. */
export const TORCH = /^Torch (on|off)\.$/;

/** The answer to "turn on the torch". The newest one follows the real light and can switch it. */
export function TorchCard({ said, now }: { said: boolean; now?: boolean }) {
  const on = now ?? said;
  return (
    <div className={on ? 'action on' : 'action'}>
      <span className="badge">
        <Icon name="torch" />
      </span>
      <span className="grow">Torch turned {on ? 'on' : 'off'}</span>
      {now !== undefined && (
        <>
          <button type="button" className="switch" role="switch" aria-checked={on} aria-label="Torch" onClick={() => phone!.torch(!on)}>
            <i />
          </button>
          <button type="button" className="pill" onClick={() => phone!.torch(!on)}>
            Turn {on ? 'off' : 'on'}
          </button>
        </>
      )}
    </div>
  );
}
