import { phone, usePhone, type PhoneState } from './phone';

/** Settings that only exist in the Android app. */
export function PhonePage() {
  const state = usePhone()!;
  const toggle = (name: 'wake' | 'locked' | 'aloud', label: string, disabled = false) => (
    <li>
      <label>
        <input type="checkbox" checked={state[name]} disabled={disabled} onChange={(e) => phone!.set(name, e.target.checked)} />
        {label}
      </label>
    </li>
  );
  return (
    <div className="routine">
      <Allow state={state} />

      <section>
        <h2>"Hey Kronos"</h2>
        <ul>
          {toggle('wake', 'Listen for "Hey Kronos" in the background', !state.microphone)}
          {toggle('locked', 'Also answer when the phone is locked')}
        </ul>
        <p className="hint">
          Listening happens on this phone, and no sound is saved or sent anywhere. A small notification shows while it is on, and it uses some battery.
          When it answers on the lock screen, anyone near the phone can ask about your day. After a restart, tap the notification to turn listening back on.
        </p>
        <div className="actions">
          <button disabled={!state.microphone} onClick={() => phone!.ask('teach')}>
            {state.taught ? 'Teach it my voice again' : 'Teach it my voice'}
          </button>
          {state.taught > 0 && <button onClick={() => phone!.ask('forget')}>Forget my voice</button>}
        </div>
        <p className="hint">
          {state.taught
            ? `It knows ${state.taught} ways you say it.`
            : 'If it misses you, teach it: say "Hey Kronos" three times. Only the sounds of the words are kept, not a recording.'}
        </p>
        {state.note && <p role="alert">{state.note}</p>}
      </section>

      <section>
        <h2>Voice</h2>
        <ul>{toggle('aloud', 'Read answers aloud in the app too')}</ul>
        <div className="actions">
          <button onClick={() => phone!.ask('voice')}>Change the phone's voice</button>
        </div>
      </section>

      <section>
        <h2>Bring my routine from the laptop</h2>
        <p className="hint">
          Copy the newest file in data/backups on your laptop to this phone, then pick it here. It replaces everything saved in this app. After that, the
          phone and the laptop are separate: a change on one doesn't show on the other. You need to enter the cloud chat key again.
        </p>
        <div className="actions">
          <button onClick={() => phone!.ask('import')}>Pick the backup file</button>
        </div>
      </section>

      <section>
        <h2>How it understands you</h2>
        <p className="hint">
          The laptop's language model is too big for a phone. Here, fixed rules read your routine questions, so unusual wording is missed more often. With cloud
          chat on, and allowed to see your routine, it helps with those too. Turn both on under My routine.
        </p>
      </section>
    </div>
  );
}

const NEEDED = [
  ['microphone', 'Microphone', 'to hear you'],
  ['overlay', 'Display over other apps', 'so I can come up when you call me'],
  ['notifications', 'Notifications and alarms', 'for reminders while the app is closed'],
  ['battery', 'Run in the background', 'so Android does not stop the listening'],
] as const;

export const missing = (state: PhoneState | null) => (state ? NEEDED.filter(([name]) => !state[name]) : []);

function Allow({ state }: { state: PhoneState }) {
  const left = missing(state);
  if (!left.length) return null;
  return (
    <section>
      <h2>Finish setting up</h2>
      <ul>
        {left.map(([name, label, why]) => (
          <li key={name}>
            <span className="grow">
              {label}, <span className="hint">{why}</span>
            </span>
            <button onClick={() => phone!.ask(name)}>Allow</button>
          </li>
        ))}
      </ul>
      <p className="hint">
        If a switch is grey in Android's settings, open Kronos under Settings, Apps, tap the three dots at the top and choose "Allow restricted settings". Android does
        this for apps that don't come from the Play Store.
      </p>
    </section>
  );
}
