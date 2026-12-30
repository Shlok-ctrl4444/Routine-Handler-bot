import { useEffect, useState, type FormEvent } from 'react';
import { phone } from '../phone/phone';
import type { Kind } from '../lock/code';
import { LockSection } from '../lock/LockSection';
import { CalendarSection } from './CalendarSection';
import { CloudSection } from './CloudSection';
import { PopUps } from './PopUps';
import { VoiceSection } from './VoiceSection';
import { DAY_NAMES, sayDate, sayTime, sayTimes, weekday, type Change, type Item, type RoutineState, type Settings } from './types';

type Props = { routine: RoutineState; change: Change; onLock: (setup: Kind | null) => void };

export function RoutinePage({ routine, change, onLock }: Props) {
  const { items, tasks, facts, done, today } = routine;
  const [task, setTask] = useState('');
  const [day, setDay] = useState('');
  const now = items.filter((item) => item.days.includes(weekday(today)));
  const events = routine.calendar.events.filter((e) => e.start.slice(0, 10) <= today);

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
        {!now.length && !events.length && <p className="hint">Nothing planned today.</p>}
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
          {events.map((e) => (
            <li key={e.key}>
              <span className="grow">{e.title}</span>
              <span className="hint">Calendar, {e.all_day ? 'all day' : sayTime(e.start.slice(11))}</span>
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
                {[t.day && sayDate(t.day), t.time && sayTime(t.time) + (t.end ? ` to ${sayTime(t.end)}` : '')].filter(Boolean).join(', ')}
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
      </section>

      <LockSection onLock={onLock} />

      <CalendarSection calendar={routine.calendar} change={change} />

      <CloudSection cloud={routine.cloud} change={change} />
      {routine.sarvam && <VoiceSection voice={routine.sarvam} change={change} />}

      <Reminders settings={routine.settings} change={change} />

      <Table routine={routine} change={change} />

      {(routine.keeps || facts.length > 0) && <section>
        <h2>What I know about you</h2>
        {!routine.keeps && <p className="hint">I noted these earlier and still use them. Appolo keeps new memories now: tell either of us "Remember that...".</p>}
        {routine.keeps && <ul>
          <li>
            <label>
              <input
                type="checkbox"
                checked={routine.notices}
                onChange={(e) => change({ type: 'routine', action: 'settings', notices: e.target.checked ? 'on' : 'off' })}
              />
              Remember things I mention in chat, such as an exam or a hobby
            </label>
          </li>
        </ul>}
        {!facts.length && <p className="hint">Nothing yet. You can also say "Remember that..." in the chat.</p>}
        <ul>
          {facts.map((f) => (
            <li key={f.id}>
              <span className="grow">{f.text}</span>
              {f.noticed && <span className="hint">you mentioned it {sayDate(f.noticed)}</span>}
              <Remove name={f.text} onClick={() => change({ type: 'routine', action: 'delete_fact', id: f.id })} />
            </li>
          ))}
        </ul>
      </section>}
    </div>
  );
}

function Reminders({ settings, change }: { settings: Settings; change: Change }) {
  const [name, setName] = useState(settings.name);
  useEffect(() => setName(settings.name), [settings.name]);
  const briefing = (key: 'morning' | 'evening', label: string, usual: string) => (
    <li>
      <label>
        <input
          type="checkbox"
          checked={!!settings[key]}
          onChange={(e) => change({ type: 'routine', action: 'settings', [key]: e.target.checked ? usual : '' })}
        />
        {label}
      </label>
      {settings[key] && <TimeField label={`${label} time`} value={settings[key]} onSave={(time) => change({ type: 'routine', action: 'settings', [key]: time })} />}
    </li>
  );
  return (
    <section>
      <h2>Reminders and briefings</h2>
      <label className="name">
        Your name
        <input
          value={name}
          maxLength={40}
          onChange={(e) => setName(e.target.value)}
          onBlur={() => name !== settings.name && change({ type: 'routine', action: 'settings', name })}
        />
      </label>
      <ul>
        {briefing('morning', 'Morning briefing', '07:30')}
        {briefing('evening', 'Evening check-in', '21:00')}
      </ul>
      {phone ? (
        <p className="hint">Reminders come as notifications, even when the app is closed.</p>
      ) : (
        <>
          <PopUps />
          <p className="hint">Reminders work while Kronos is running and this page is open, even behind other windows.</p>
        </>
      )}
    </section>
  );
}

/** Saves when the field is left, so half-typed times are not sent. */
function TimeField({ label, value, onSave }: { label: string; value: string; onSave: (time: string) => void }) {
  const [time, setTime] = useState(value);
  useEffect(() => setTime(value), [value]);
  return (
    <input
      type="time"
      aria-label={label}
      value={time}
      onChange={(e) => setTime(e.target.value)}
      onBlur={() => (time ? time !== value && onSave(time) : setTime(value))}
    />
  );
}

type Row = Item & { key: number };
let nextKey = 0;
const toRows = (items: Item[]): Row[] => items.map((item) => ({ ...item, key: nextKey++ }));

/** The weekly table. Edits stay on the page until Save. */
function Table({ routine, change }: Omit<Props, 'onLock'>) {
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
          <label className="remind">
            <input type="checkbox" checked={!!row.remind} onChange={(e) => set(row.key, { remind: Number(e.target.checked) })} />
            Remind me when it starts
          </label>
        </div>
      ))}
      <div className="actions">
        <button
          onClick={() => update([...rows, { id: null, activity: '', days: '0123456', start: '', end: null, remind: 0, key: nextKey++ }])}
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
