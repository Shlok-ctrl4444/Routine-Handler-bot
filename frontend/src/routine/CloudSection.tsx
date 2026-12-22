import { useState, type FormEvent } from 'react';
import { phone } from '../phone/phone';
import type { Change, CloudState } from './types';

const here = phone ? 'this phone' : 'this computer';

/** The switch for the optional cloud model, and the box for its key. */
export function CloudSection({ cloud, change }: { cloud: CloudState; change: Change }) {
  const [key, setKey] = useState('');
  const { name } = cloud;
  const connect = (event: FormEvent) => {
    event.preventDefault();
    if (key.trim() && change({ type: 'cloud', action: 'connect', key })) setKey('');
  };

  if (!cloud.connected) {
    return (
      <section>
        <h2>Cloud chat (optional)</h2>
        <p className="hint">
          A much larger model at {name} can answer everyday chat. Your routine, tasks and reminders are still handled on {here}.{' '}
          {phone ? 'Without it, I can only talk about your routine.' : 'Without it, everything stays here and the local model answers.'}
        </p>
        <ol className="hint">
          <li>
            Create a free account and key at{' '}
            <a href="https://console.groq.com/keys" target="_blank" rel="noreferrer">
              console.groq.com
            </a>
            . {name} requires you to be 18 or older.
          </li>
          <li>
            Turn on Zero Data Retention in{' '}
            <a href="https://console.groq.com/settings/data-controls" target="_blank" rel="noreferrer">
              Data Controls
            </a>
            , so {name} keeps no logs of your chats.
          </li>
          <li>Paste the key here.</li>
        </ol>
        {cloud.problem && <p role="alert">{cloud.problem}</p>}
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
      <h2>Cloud chat</h2>
      <ul>
        <li>
          <label>
            <input
              type="checkbox"
              checked={cloud.on}
              onChange={(e) => change({ type: 'cloud', action: 'turn', on: e.target.checked ? 'on' : 'off' })}
            />
            Use {name} for everyday chat
          </label>
        </li>
        <li>
          <label>
            <input
              type="checkbox"
              checked={cloud.shares}
              disabled={!cloud.on}
              onChange={(e) => change({ type: 'cloud', action: 'turn', shares: e.target.checked ? 'on' : 'off' })}
            />
            Let it see my routine, tasks, calendar and what Kronos knows about me
          </label>
        </li>
      </ul>
      <p className="hint">
        {!cloud.on
          ? `Off. Nothing you say leaves ${here}.`
          : cloud.shares
            ? `${name} gets your recent chat, your name and the things above.${phone ? ' It also helps to understand unusual wording.' : ''}`
            : `${name} gets only messages Kronos doesn't handle itself, and its own earlier answers.`}
        {cloud.on && cloud.left !== null && ` ${cloud.left} answers left for now.`}
      </p>
      {cloud.problem && <p role="alert">{cloud.problem} {phone ? '' : 'The local model is answering instead.'}</p>}
      <div className="actions">
        <button onClick={() => change({ type: 'cloud', action: 'forget' })}>Remove the key</button>
      </div>
    </section>
  );
}
