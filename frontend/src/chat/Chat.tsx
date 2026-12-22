import { useLayoutEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react';
import { Avatar } from '../avatar/Avatar';
import { TalkButton } from '../voice/TalkButton';
import { useChat } from './useChat';

export function Chat() {
  const { messages, partial, state, playing, player, connected, error, setError, send } = useChat();
  const [listening, setListening] = useState(false);
  const thinking = state === 'thinking';
  const busy = state !== 'idle' || playing;
  const [draft, setDraft] = useState('');
  const log = useRef<HTMLDivElement>(null);
  const follow = useRef(true);

  // Follow new text, unless the user has scrolled up to read.
  useLayoutEffect(() => {
    if (follow.current && log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [messages, partial, thinking]);

  const submit = (event?: FormEvent) => {
    event?.preventDefault();
    const text = draft.trim();
    if (!text || thinking || !send({ type: 'text', text })) return;
    void player?.wake();
    follow.current = true;
    setDraft('');
  };
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      submit();
    }
  };

  return (
    <div className="app">
      <Avatar state={listening ? 'listening' : thinking && !partial ? 'thinking' : 'idle'} player={player} />
      <main>
        <header>
          <h1>Routine assistant</h1>
          <button onClick={() => send({ type: 'new' })} disabled={!connected || (!messages.length && !thinking)}>
            New chat
          </button>
        </header>
        <div
          className="log"
          ref={log}
          role="log"
          aria-label="Conversation"
          tabIndex={0}
          onScroll={({ currentTarget: el }) => (follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40)}
        >
          {connected && !messages.length && !thinking && (
            <p className="empty">Tell me about your day, or ask me to help plan it.</p>
          )}
          {messages.map((m) => (
            <div key={m.id} className={`message ${m.role}`}>
              {m.content}
              {m.stopped && <small>Stopped</small>}
            </div>
          ))}
          {thinking && <div className="message assistant">{partial || <span className="dots">Thinking</span>}</div>}
        </div>
        <p className="status" role="status">
          {!connected ? 'Connecting to the assistant...' : error}
        </p>
        {player && (
          <TalkButton
            disabled={!connected}
            onStart={() => {
              send({ type: 'stop' });
              setError('');
              void player.wake();
              follow.current = true;
            }}
            onListening={setListening}
            onSound={send}
            onProblem={setError}
          />
        )}
        <form onSubmit={submit}>
          <textarea
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={onKeyDown}
            rows={2}
            maxLength={4000}
            placeholder="Type a message"
            aria-label="Message"
            autoFocus
          />
          {busy && (thinking || !draft.trim()) ? (
            <button type="button" className="stop" onClick={() => send({ type: 'stop' })}>
              Stop
            </button>
          ) : (
            <button className="send" disabled={!connected || !draft.trim()}>
              Send
            </button>
          )}
        </form>
      </main>
    </div>
  );
}
