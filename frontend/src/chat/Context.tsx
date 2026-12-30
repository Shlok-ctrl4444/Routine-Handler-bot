import { useEffect, useState } from 'react';
import { sayTime, weekday, type RoutineState } from '../routine/types';
import { Icon } from './Icon';

type Props = { routine: RoutineState | null; torch?: boolean; model: string; doing: string };

/** The strip under the name: the time and what comes next on the left, what is going on on the right. */
export function Context({ routine, torch, model, doing }: Props) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(timer);
  }, []);
  const [time, half] = now.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' }).split(/\s/);
  const clock = `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`;
  const today = routine?.items.filter((i) => i.days.includes(weekday(routine.today)));
  const next = today?.filter((i) => i.start > clock && !routine!.done.includes(i.id!)).sort((a, b) => a.start.localeCompare(b.start))[0];
  return (
    <div className="context">
      <div>
        <time>
          {time}
          <small>{half}</small>
        </time>
        <p>{now.toLocaleDateString('en-US', { weekday: 'long', month: 'long', day: 'numeric' })}</p>
        {next ? <p>{next.activity}, {sayTime(next.start)}</p> : !!today?.length && <p>Nothing else planned</p>}
      </div>
      <dl>
        {torch === undefined ? (
          <div>
            <Icon name="chat" />
            <dt>Model:</dt>
            <dd>{model}</dd>
          </div>
        ) : (
          <div className={torch ? 'lit' : undefined}>
            <Icon name="torch" />
            <dt>Torch:</dt>
            <dd>{torch ? 'On' : 'Off'}</dd>
          </div>
        )}
        <div>
          <Icon name="chip" />
          <dt>System:</dt>
          <dd>{doing}</dd>
        </div>
      </dl>
    </div>
  );
}
