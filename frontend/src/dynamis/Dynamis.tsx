import { Icon } from '../chat/Icon';
import { STONES, type Finger, type Gem } from './gems';

type Props = { gems: Gem[] | null; chosen: Finger | null; problem: string; onChoose: (finger: Finger | null) => void };

/** The five stones as ordinary buttons, next to the hand. They do the same as a tap on the stone itself. */
export function Dynamis({ gems, chosen, problem, onChoose }: Props) {
  return (
    <div className="routine dynamis">
      <div>
        <h2>Dynamis</h2>
        <p className="hint">Each stone can hold one skill. Tap one here or on the hand.</p>
      </div>
      {problem && <p className="hint">{problem}</p>}
      <ul>
        {gems?.map((gem) => {
          const look = STONES[gem.finger];
          const on = chosen === gem.finger;
          return (
            <li key={gem.finger}>
              <button aria-pressed={on} className={gem.skill ? 'stone' : 'stone empty'} style={{ '--stone': look.color, '--deep': look.deep } as React.CSSProperties} onClick={() => onChoose(on ? null : gem.finger)}>
                <i aria-hidden="true" />
                <span>
                  <b>{gem.skill?.name ?? 'Empty'}</b>
                  <small>{look.finger}, {look.stone.toLowerCase()}</small>
                </span>
                {gem.ready && <Icon name="next" />}
              </button>
              {(on || gem.skill) && <p className="hint">{gem.ready ? gem.skill!.about : gem.why}</p>}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
