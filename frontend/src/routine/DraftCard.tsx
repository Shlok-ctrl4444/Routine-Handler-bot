import { sayDays, sayTimes, type Change, type Item } from './types';

type Props = { draft: Item[]; saved: Item[]; change: Change; onEdit: () => void };

const same = (a: Item, b: Item) => a.activity === b.activity && a.days === b.days && a.start === b.start && a.end === b.end && !a.remind === !b.remind;

/** Shows what a proposed change adds and removes, and asks for a yes. */
export function DraftCard({ draft, saved, change, onEdit }: Props) {
  const added = draft.filter((item) => !saved.some((s) => same(s, item)));
  const removed = saved.filter((item) => !draft.some((d) => same(d, item)));
  const row = (item: Item, kind: 'added' | 'removed') => (
    <li key={`${kind}${item.activity}${item.start}${item.days}`} className={kind}>
      <span>{item.activity}</span>
      <span>{sayTimes(item)}</span>
      <span>{sayDays(item.days)}</span>
      {!!item.remind && <span>Reminder on</span>}
      {removed.length > 0 && <span>{kind === 'added' ? 'New' : 'Remove'}</span>}
    </li>
  );
  return (
    <section className="draft" aria-label="Change to save">
      <ul>
        {removed.map((item) => row(item, 'removed'))}
        {added.map((item) => row(item, 'added'))}
      </ul>
      <div className="actions">
        <button className="send" onClick={() => change({ type: 'routine', action: 'save', items: draft })}>
          Save
        </button>
        <button onClick={onEdit}>Edit</button>
        <button onClick={() => change({ type: 'routine', action: 'discard' })}>Don't save</button>
      </div>
    </section>
  );
}
