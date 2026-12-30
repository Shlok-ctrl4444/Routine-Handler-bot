import { useState, type FormEvent } from 'react';
import { phone } from '../phone/phone';
import type { AppoloState, ChangeMemory, Memory, MemoryDetails } from './types';

const here = phone ? 'this phone' : 'this computer';
const KINDS: Record<string, string> = {
  intention: 'Plan',
  goal: 'Goal',
  task: 'Task',
  event: 'Event',
  preference: 'Preference',
  opinion: 'Opinion',
  fact: 'Fact',
  device: 'Device',
  habit: 'Habit',
  workflow: 'Way of doing something',
  knowledge: 'Knowledge',
};
const GROUPS: [string, string[]][] = [
  ['Plans and tasks', ['intention', 'goal', 'task']],
  ['Events', ['event']],
  ['Likes and opinions', ['preference', 'opinion']],
  ['Facts', ['fact', 'device', 'knowledge']],
  ['Habits', ['habit', 'workflow']],
];
const READ_BY = { rules: `understood on ${here}`, local: 'understood by the local model', cloud: 'understood by Groq', user: 'written by you' };
const day = (time: string) => new Date(time).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });

type Props = { appolo: AppoloState; details: MemoryDetails | null; change: ChangeMemory; onKey: () => void; voices: boolean };

/** Everything APPOLO knows, to look at, correct and remove. */
export function MemoryPage({ appolo, details, change, onKey, voices }: Props) {
  const [search, setSearch] = useState('');
  const [group, setGroup] = useState('');
  const [open, setOpen] = useState('');
  const words = search.toLowerCase().split(/\s+/).filter(Boolean);
  const kinds = GROUPS.find(([name]) => name === group)?.[1];
  const found = appolo.memories.filter((m) => {
    const all = `${m.text} ${m.said} ${m.topics.join(' ')} ${m.entities.join(' ')}`.toLowerCase();
    return words.every((w) => all.includes(w)) && (!kinds || kinds.includes(m.category));
  });
  const kept = found.filter((m) => m.status === 'active');
  const done = found.filter((m) => m.status === 'done');
  const forgotten = found.filter((m) => m.status === 'forgotten');
  const row = (m: Memory) => (
    <Row
      key={m.id}
      memory={m}
      open={open === m.id}
      details={details?.id === m.id ? details : null}
      change={change}
      onOpen={() => {
        if (open !== m.id) change({ type: 'memory', action: 'details', id: m.id });
        setOpen(open === m.id ? '' : m.id);
      }}
    />
  );

  return (
    <div className="routine memories">
      {appolo.problem && <p role="alert">{appolo.problem}</p>}
      <section>
        <h2>What I remember</h2>
        {appolo.memories.length > 0 && (
          <>
            <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search your memories" aria-label="Search your memories" />
            <div className="chips">
              {GROUPS.filter(([, of]) => appolo.memories.some((m) => m.status === 'active' && of.includes(m.category))).map(([name]) => (
                <button key={name} aria-pressed={group === name} onClick={() => setGroup(group === name ? '' : name)}>
                  {name}
                </button>
              ))}
            </div>
          </>
        )}
        <ul>{kept.map(row)}</ul>
        {!kept.length && <p className="hint">{appolo.memories.length ? 'Nothing here fits.' : 'Nothing yet. Say "Remember that my laptop has 16GB RAM", or type it in the chat.'}</p>}
      </section>
      {done.length > 0 && (
        <details>
          <summary>Finished ({done.length})</summary>
          <ul>{done.map(row)}</ul>
        </details>
      )}
      {forgotten.length > 0 && (
        <details>
          <summary>Forgotten ({forgotten.length})</summary>
          <p className="hint">I don't use these any more. They are erased for good 30 days after you removed them.</p>
          <ul>{forgotten.map(row)}</ul>
        </details>
      )}

      <section>
        <h2>How I understand you</h2>
        <ul>
          <li>
            <label>
              <input
                type="checkbox"
                checked={appolo.cloud && appolo.connected}
                disabled={!appolo.connected}
                onChange={(e) => change({ type: 'memory', action: 'cloud', on: e.target.checked ? 'on' : 'off' })}
              />
              Let Groq read what I tell APPOLO
            </label>
          </li>
        </ul>
        <p className="hint">
          {appolo.cloud && appolo.connected
            ? 'On. Groq gets your new message, the last few sentences here and at most five memories that share words with it. For advice it gets up to twelve. It never gets the whole list, and it can never change anything itself.'
            : `Off. Nothing you tell me leaves ${here}. Groq understands unusual sentences better${phone ? ', because this phone has no language model of its own' : ' and faster than the local model'}.`}
        </p>
        {!appolo.connected && (
          <div className="actions">
            <button onClick={onKey}>Add a Groq key</button>
          </div>
        )}
      </section>

      {voices && (
        <section>
          <h2>My voice</h2>
          <div className="name">
            <select value={appolo.voice} aria-label="APPOLO's voice" onChange={(e) => change({ type: 'memory', action: 'voice', voice: e.target.value })}>
              <option value="bright">Bright and calm</option>
              <option value="low">Low and calm</option>
            </select>
            <button onClick={() => change({ type: 'memory', action: 'try' })}>Hear it</button>
          </div>
        </section>
      )}

      <section>
        <h2>Where it is kept</h2>
        <p className="hint">
          {appolo.where ? `In ${appolo.where} on ${here}, apart from Kronos's data.` : `On ${here}, apart from Kronos's data.`} The laptop and the phone don't share memories.
          {!phone && ' A readable copy is saved in data/backups once a day.'}
        </p>
        {appolo.facts > 0 && (
          <>
            <p className="hint">
              Kronos has noticed {appolo.facts} {appolo.facts === 1 ? 'thing' : 'things'} about you. I can copy them here. Kronos keeps his own.
            </p>
            <div className="actions">
              <button disabled={!appolo.open} onClick={() => change({ type: 'memory', action: 'copy' })}>
                Copy what Kronos knows
              </button>
            </div>
          </>
        )}
      </section>
    </div>
  );
}

type RowProps = { memory: Memory; open: boolean; details: MemoryDetails | null; change: ChangeMemory; onOpen: () => void };

function Row({ memory: m, open, details, change, onOpen }: RowProps) {
  const [editing, setEditing] = useState(false);
  const act = (action: 'forget' | 'restore' | 'erase' | 'done') => change({ type: 'memory', action, id: m.id });
  return (
    <li className={open ? 'memory open' : 'memory'}>
      <button className="line" aria-expanded={open} onClick={onOpen}>
        <span>{m.text}</span>
        <small>
          {KINDS[m.category]}
          {m.past && m.status === 'active' && ', over'}
        </small>
      </button>
      {open && editing && <Edit memory={m} change={change} onClose={() => setEditing(false)} />}
      {open && !editing && (
        <>
          <p className="hint">
            You said "{m.said}" on {day(m.created)}, {READ_BY[m.read_by]}.
          </p>
          {details && details.links.length > 0 && (
            <ul className="hint">
              {details.links.map((l) => (
                <li key={l.id + l.kind}>
                  {l.kind === 'conflicts' ? 'Contradicts' : 'Goes with'}: {l.text}
                </li>
              ))}
            </ul>
          )}
          {details && details.versions.length > 0 && (
            <ul className="hint">
              {details.versions.map((v, i) => (
                <li key={i}>
                  Until {day(v.changed)}: {v.content} {v.when} ({v.why})
                </li>
              ))}
            </ul>
          )}
          <div className="actions">
            {m.status === 'forgotten' ? (
              <>
                <button onClick={() => act('restore')}>Bring back</button>
                <button onClick={() => act('erase')}>Erase for good</button>
              </>
            ) : (
              <>
                <button onClick={() => setEditing(true)}>Edit</button>
                {m.status === 'done' ? (
                  <button onClick={() => act('restore')}>Not finished</button>
                ) : (
                  ['task', 'intention', 'goal'].includes(m.category) && <button onClick={() => act('done')}>Finished</button>
                )}
                <button onClick={() => act('forget')}>Forget</button>
              </>
            )}
          </div>
        </>
      )}
    </li>
  );
}

function Edit({ memory: m, change, onClose }: { memory: Memory; change: ChangeMemory; onClose: () => void }) {
  const [content, setContent] = useState(m.content);
  const [category, setCategory] = useState(m.category);
  const [starts, setStarts] = useState(m.starts ?? '');
  const [uncertain, setUncertain] = useState(m.uncertain);
  const save = (event: FormEvent) => {
    event.preventDefault();
    if (change({ type: 'memory', action: 'edit', id: m.id, content, category, starts: starts || null, uncertain })) onClose();
  };
  return (
    <form onSubmit={save}>
      <input value={content} maxLength={300} onChange={(e) => setContent(e.target.value)} aria-label="The memory" />
      <select value={category} onChange={(e) => setCategory(e.target.value)} aria-label="Kind">
        {Object.entries(KINDS).map(([id, name]) => (
          <option key={id} value={id}>
            {name}
          </option>
        ))}
      </select>
      <input type="date" value={starts} onChange={(e) => setStarts(e.target.value)} aria-label="Day" />
      <label className="remind">
        <input type="checkbox" checked={uncertain} onChange={(e) => setUncertain(e.target.checked)} /> Not certain
      </label>
      <button disabled={!content.trim()}>Save</button>
      <button type="button" onClick={onClose}>
        Cancel
      </button>
    </form>
  );
}
