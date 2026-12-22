import { useState, type FormEvent } from 'react';
import { phone } from '../phone/phone';
import { sayDate, sayTime, type CalendarChange, type CalendarState } from './types';

type Props = { calendar: CalendarState; change: (change: CalendarChange) => boolean };

export function CalendarSection({ calendar, change }: Props) {
  const [address, setAddress] = useState('');
  const connect = (event: FormEvent) => {
    event.preventDefault();
    if (address.trim() && change({ type: 'calendar', action: 'connect', address })) setAddress('');
  };

  if (!calendar.connected) {
    return (
      <section>
        <h2>Google Calendar</h2>
        <p className="hint">Connect it to hear your events with your routine. Kronos reads your calendar and never changes it.</p>
        <ol className="hint">
          <li>
            On a computer, open{' '}
            <a href="https://calendar.google.com/calendar/u/0/r/settings" target="_blank" rel="noreferrer">
              Google Calendar settings
            </a>
            .
          </li>
          <li>On the left, pick your calendar under "Settings for my calendars".</li>
          <li>Under "Integrate calendar", copy the "Secret address in iCal format".</li>
        </ol>
        <form onSubmit={connect}>
          <input
            value={address}
            onChange={(e) => setAddress(e.target.value)}
            placeholder="Paste the secret address"
            aria-label="Secret address in iCal format"
            autoComplete="off"
            spellCheck={false}
          />
          <button disabled={!address.trim()}>Connect</button>
        </form>
        <p className="hint">Anyone with this address can read your calendar, so don't share it. It is saved only on this {phone ? 'phone' : 'computer'}.</p>
      </section>
    );
  }

  const [day, time] = calendar.updated.split('T');
  return (
    <section>
      <h2>Google Calendar</h2>
      <p className="hint">
        Connected. Last read {sayDate(day)}, {sayTime(time)}, {phone ? 'and again when you open the app.' : 'and again every 10 minutes.'}
      </p>
      {calendar.problem && <p role="alert">{calendar.problem} Showing the events from the last read.</p>}
      {!calendar.events.length && <p className="hint">No events in the next 7 days.</p>}
      <ul>
        {calendar.events.map((e) => (
          <li key={e.key}>
            <span className="grow">{e.title}</span>
            <span className="hint">
              {sayDate(e.start.slice(0, 10))}, {e.all_day ? 'all day' : sayTime(e.start.slice(11))}
            </span>
          </li>
        ))}
      </ul>
      <label className="name">
        Remind me
        <select value={calendar.remind} onChange={(e) => change({ type: 'calendar', action: 'remind', minutes: e.target.value })}>
          <option value="off">Never</option>
          <option value="0">When an event starts</option>
          <option value="10">10 minutes before</option>
          <option value="30">30 minutes before</option>
        </select>
      </label>
      <div className="actions">
        <button onClick={() => change({ type: 'calendar', action: 'refresh' })}>Read again now</button>
        <button onClick={() => change({ type: 'calendar', action: 'disconnect' })}>Disconnect</button>
      </div>
    </section>
  );
}
