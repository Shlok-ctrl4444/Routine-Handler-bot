import { useState, type FormEvent } from 'react';
import { phone } from '../phone/phone';
import type { Change, VoiceState } from './types';

const usual = phone ? "the phone's own voice" : 'the usual voice';

/** The optional Indian English voice, and the box for its key. */
export function VoiceSection({ voice, change }: { voice: VoiceState; change: Change }) {
  const [key, setKey] = useState('');
  const { name } = voice;
  const connect = (event: FormEvent) => {
    event.preventDefault();
    if (key.trim() && change({ type: 'sarvam', action: 'connect', key })) setKey('');
  };

  if (!voice.connected) {
    return (
      <section>
        <h2>Indian English voice (optional)</h2>
        <p className="hint">
          Kronos can speak with an Indian English voice from {name}. While it is on, everything he says aloud is sent to {name}, including your
          routine and reminders. What you say is not. Without internet or credit, {usual} speaks.
        </p>
        <ol className="hint">
          <li>
            Create an account and a key at{' '}
            <a href="https://indus.sarvam.ai/key-management" target="_blank" rel="noreferrer">
              indus.sarvam.ai
            </a>
            . New accounts get ₹100 of free credit, enough for about 50,000 characters of speech.
          </li>
          <li>
            In{' '}
            <a href="https://indus.sarvam.ai/settings/workspace/data-policy" target="_blank" rel="noreferrer">
              Data policy
            </a>
            , choose No retention. Otherwise {name} keeps what it is sent for good.
          </li>
          <li>Copy the key straight away, because {name} shows it only once.</li>
          <li>Paste the key here.</li>
        </ol>
        {voice.problem && <p role="alert">{voice.problem}</p>}
        <form onSubmit={connect}>
          <input
            type="password"
            value={key}
            onChange={(e) => setKey(e.target.value)}
            placeholder={`Paste the ${name} key`}
            aria-label={`${name} key`}
            autoComplete="off"
            spellCheck={false}
          />
          <button disabled={!key.trim()}>Connect</button>
        </form>
        <p className="hint">The key works like a password. It is kept {phone ? 'encrypted on this phone' : "in this computer's password store"} and sent only to {name}.</p>
      </section>
    );
  }

  return (
    <section>
      <h2>Indian English voice</h2>
      <ul>
        <li>
          <label>
            <input
              type="checkbox"
              checked={voice.on}
              onChange={(e) => change({ type: 'sarvam', action: 'turn', on: e.target.checked ? 'on' : 'off' })}
            />
            Speak with {name}'s voice
          </label>
        </li>
        <li>
          <select value={voice.voice} aria-label="Voice" onChange={(e) => change({ type: 'sarvam', action: 'turn', voice: e.target.value })}>
            {Object.entries(voice.voices).map(([id, label]) => (
              <option key={id} value={id}>
                {label}
              </option>
            ))}
          </select>
          <button onClick={() => change({ type: 'sarvam', action: 'try' })}>Hear it</button>
        </li>
      </ul>
      <p className="hint">
        {voice.on ? `Everything Kronos says aloud is sent to ${name}.` : `Off. Kronos uses ${usual}, on this ${phone ? 'phone' : 'computer'}.`} About ₹{voice.spent.toFixed(2)} of
        credit used from here.{phone && ' The laptop counts its own use separately.'}
      </p>
      {voice.problem && <p role="alert">{voice.problem} Kronos is using {usual} instead.</p>}
      <div className="actions">
        <button onClick={() => change({ type: 'sarvam', action: 'forget' })}>Remove the key</button>
      </div>
    </section>
  );
}
