import { useEffect, useState, type FormEvent } from 'react';
import { DAY_NAMES, sayDate, sayTime, sayTimes, weekday, type Change, type Item, type RoutineState } from './types';

type Props = { routine: RoutineState; change: Change };

export function RoutinePage({ routine, change }: Props) {
  const { items, tasks, facts, done, today } = routine;
  const [task, setTask] = useState('');
  const [day, setDay] = useState('');
  const now = items.filter((item) => item.days.includes(weekday(today)));

  const addTask = (event: FormEvent) => {
    event.preventDefault();
    if (task.trim() && change({ type: 'routine', action: 'add_task', text: task, day: day || null })) {
      setTask('');
      setDay('');
    }
  };

  return (
    <div className="routine">
      <section>
        <h2>Today, {sayDate(today)}</h2>
        {!now.length && <p className="hint">Nothing from your routine today.</p>}
        <ul>
          {now.map((item) => (
            <li key={item.id}>
              <label>
                <input
                  type="checkbox"
                  checked={done.includes(item.id!)}
                  onChange={(e) => change({ type: 'routine', action: 'mark', id: item.id!, done: e.target.checked })}
                />
                {item.activity}
              </label>
              <span className="hint">{sayTimes(item)}</span>
            </li>
          ))}
        </ul>
      </section>

      <section>
        <h2>Tasks and reminders</h2>
        <ul>
          {tasks.map((t) => (
            <li key={t.id}>
              <label>
                <input
                  type="checkbox"
                  checked={false}
                  onChange={() => change({ type: 'routine', action: 'finish_task', id: t.id })}
                />
                {t.text}
              </label>
              <span className="hint">
                {[t.day && sayDate(t.day), t.time && sayTime(t.time)].filter(Boolean).join(', ')}
              </span>
              <Remove name={t.text} onClick={() => change({ type: 'routine', action: 'delete_task', id: t.id })} />
            </li>
          ))}
        </ul>
        <form onSubmit={addTask}>
          <input value={task} onChange={(e) => setTask(e.target.value)} placeholder="New task" aria-label="New task" maxLength={200} />
          <input type="date" value={day} onChange={(e) => setDay(e.target.value)} aria-label="Due date, optional" />
          <button disabled={!task.trim()}>Add</button>
        </form>
        <p className="hint">Reminders are saved here, but the assistant can't alert you yet.</p>
      </section>

      <Table routine={routine} change={change} />

      <section>
        <h2>What you asked me to remember</h2>
        {!facts.length && <p className="hint">Nothing yet. Say "Remember that..." in the chat.</p>}
        <ul>
          {facts.map((f) => (
            <li key={f.id}>
              <span className="grow">{f.text}</span>
              <Remove name={f.text} onClick={() => change({ type: 'routine', action: 'delete_fact', id: f.id })} />
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

type Row = Item & { key: number };
let nextKey = 0;
const toRows = (items: Item[]): Row[] => items.map((item) => ({ ...item, key: nextKey++ }));

/** The weekly table. Edits stay on the page until Save. */
function Table({ routine, change }: Props) {
  const source = routine.draft ?? routine.items;
  const version = JSON.stringify(source);
  const [rows, setRows] = useState(() => toRows(source));
  const [edited, setEdited] = useState(false);

  // Take over what the assistant saved or suggested.
  useEffect(() => {
    setRows(toRows(JSON.parse(version)));
    setEdited(false);
  }, [version]);

  const update = (next: Row[]) => {
    setRows(next);
    setEdited(true);
  };
  const set = (key: number, values: Partial<Item>) => update(rows.map((r) => (r.key === key ? { ...r, ...values } : r)));
  const toggle = (row: Row, d: string) =>
    set(row.key, { days: row.days.includes(d) ? row.days.replace(d, '') : [...row.days, d].sort().join('') });
  const ready = rows.every((r) => r.activity.trim() && r.start && r.days);
  const pending = edited || routine.draft !== null;

  return (
    <section>
      <h2>Weekly routine</h2>
      {!rows.length && <p className="hint">Add activities here, or describe your usual day in the chat.</p>}
      {rows.map((row) => (
        <div className="row" key={row.key} role="group" aria-label={row.activity || 'New activity'}>
          <input
            value={row.activity}
            onChange={(e) => set(row.key, { activity: e.target.value })}
            placeholder="Activity"
            aria-label="Activity"
            maxLength={200}
          />
          <Remove name={row.activity || 'new activity'} onClick={() => update(rows.filter((r) => r.key !== row.key))} />
          <div className="times">
            <input type="time" value={row.start} onChange={(e) => set(row.key, { start: e.target.value })} aria-label="Starts" />
            <span>to</span>
            <input
              type="time"
              value={row.end ?? ''}
              onChange={(e) => set(row.key, { end: e.target.value || null })}
              aria-label="Ends, optional"
            />
          </div>
          <div className="days">
            {DAY_NAMES.map((name, i) => (
              <button
                key={name}
                type="button"
                aria-pressed={row.days.includes(String(i))}
                aria-label={name}
                onClick={() => toggle(row, String(i))}
              >
                {name.slice(0, 2)}
              </button>
            ))}
          </div>
        </div>
      ))}
      <div className="actions">
        <button
          onClick={() => update([...rows, { id: null, activity: '', days: '0123456', start: '', end: null, key: nextKey++ }])}
        >
          Add activity
        </button>
        {pending && (
          <>
            <button
              className="send"
              disabled={!ready}
              onClick={() => change({ type: 'routine', action: 'save', items: rows.map(({ key: _, ...item }) => item) })}
            >
              Save
            </button>
            <button
              onClick={() => {
                setRows(toRows(routine.items));
                setEdited(false);
                if (routine.draft) change({ type: 'routine', action: 'discard' });
              }}
            >
              Don't save
            </button>
          </>
        )}
      </div>
      {pending && !ready && <p className="hint">Each activity needs a name, a start time and at least one day.</p>}
    </section>
  );
}

function Remove({ name, onClick }: { name: string; onClick: () => void }) {
  return (
    <button type="button" className="remove" aria-label={`Remove ${name}`} title="Remove" onClick={onClick}>
      ×
    </button>
  );
}
