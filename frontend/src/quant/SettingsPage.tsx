import { phone } from '../phone/phone';
import { useState } from 'react';
import type { Ask, Settings } from './types';

export function SettingsPage({ settings, setSettings, ask, versions }: { settings: Settings; setSettings: (s: Settings) => void; ask: Ask; versions: Record<string, string> }) {
  const [busy, setBusy] = useState('');
  const [problem, setProblem] = useState<Record<string, string>>({});
  const change = async (of: string, what: string, args: object, form?: HTMLFormElement) => {
    setBusy(of);
    setProblem({});
    try {
      setSettings(await ask<Settings>(what, args).answer);
      form?.reset();
    } catch (error) {
      setProblem({ [of]: (error as Error).message });
    } finally {
      setBusy('');
    }
  };
  return (
    <div className="q-settings">
      {settings.problem && <p className="status">{settings.problem}</p>}
      {settings.models.map((m) => (
        <section key={m.id} className="q-card">
          <h3>{m.name} <span className={m.connected ? 'q-tag established' : 'q-tag'}>{m.connected ? 'Connected' : 'Not connected'}</span></h3>
          <p>{m.good_for} {m.privacy}</p>
          {m.connected ? (
            <button disabled={!!busy} onClick={() => void change(m.id, 'disconnect', { model: m.id })}>Remove the key</button>
          ) : (
            <>
              {m.id === 'glm' ? (
                <ol className="hint">
                  <li>Open <a href={m.key_page} target="_blank" rel="noreferrer">Workers AI on Cloudflare</a> and choose Use REST API.</li>
                  <li>Create a Workers AI API token and copy it.</li>
                  <li>Copy the account ID from the same page.</li>
                </ol>
              ) : (
                <ol className="hint">
                  <li>Open <a href={m.key_page} target="_blank" rel="noreferrer">Google AI Studio</a> and create an API key.</li>
                </ol>
              )}
              <form className="q-form plain" autoComplete="off" onSubmit={(e) => { e.preventDefault(); const f = e.currentTarget; const d = new FormData(f); void change(m.id, 'connect', { model: m.id, key: d.get('key'), account: d.get('account') ?? '' }, f); }}>
                {m.needs_account && <label className="q-field wide"><span>Account ID</span><input name="account" className="mono" spellCheck={false} /></label>}
                <label className="q-field wide"><span>{m.needs_account ? 'API token' : 'API key'}</span><input name="key" type="password" autoComplete="off" /></label>
                <button className="send" disabled={!!busy}>{busy === m.id ? 'Checking...' : 'Connect'}</button>
              </form>
            </>
          )}
          {problem[m.id] && <p className="status" role="alert">{problem[m.id]}</p>}
        </section>
      ))}
      <section className="q-card">
        <h3>Upstox prices <span className={settings.tokens.upstox ? 'q-tag established' : 'q-tag'}>{settings.tokens.upstox ? 'Token saved' : 'Optional'}</span></h3>
        <p>Your broker's own history for the NSE and BSE, with more intraday data than Yahoo. The access token ends every day, so it has to be pasted again.</p>
        <form className="q-form plain" onSubmit={(e) => { e.preventDefault(); const f = e.currentTarget; void change('upstox', 'token', { provider: 'upstox', token: new FormData(f).get('token') }, f); }}>
          <label className="q-field wide"><span>Access token</span><input name="token" type="password" autoComplete="off" /></label>
          <div className="actions">
            <button className="send" disabled={!!busy}>Save</button>
            {settings.tokens.upstox && <button type="button" onClick={() => void change('upstox', 'token', { provider: 'upstox', token: '' })}>Remove</button>}
          </div>
        </form>
        {problem.upstox && <p className="status" role="alert">{problem.upstox}</p>}
      </section>
      <section className="q-card">
        <h3>What leaves this {phone ? 'phone' : 'computer'}</h3>
        <p>Your question, QUANT's own conversation and the main numbers of its results go to the model you chose, and only when a request needs one. Price requests go to the provider you chose. Kronos's conversations and Apollo's memories are never sent. Keys stay in {phone ? "Android's key store. Prices and results stay in the app, apart from the ones on your laptop" : "Windows' password store"}.</p>
        <p className="hint">Results here are research, not financial advice. Made with {Object.entries(versions).map(([k, v]) => `${k} ${v}`).join(', ')}.</p>
      </section>
    </div>
  );
}
