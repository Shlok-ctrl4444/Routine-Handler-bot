import { useEffect, useLayoutEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react';
import { Avatar } from '../avatar/Avatar';
import { phone, useEars, usePhone } from '../phone/phone';
import { missing, PhonePage } from '../phone/PhonePage';
import { DraftCard } from '../routine/DraftCard';
import { RoutinePage } from '../routine/RoutinePage';
import { SoundPrompt } from '../voice/SoundPrompt';
import { TalkButton } from '../voice/TalkButton';
import { useChat } from './useChat';

export function Chat() {
  const { messages, listening: micOpen, lastAlert, setLastAlert, routine, partial, state, playing, player, connected, error, setError, send } = useChat();
  const [page, setPage] = useState<'chat' | 'routine' | 'phone'>('chat');
  const [holding, setListening] = useState(false);
  const ears = useEars();
  const listening = holding || ears.state === 'listening';
  const setUp = missing(usePhone());
  const thinking = state === 'thinking';
  const busy = state !== 'idle' || playing;
  const [draft, setDraft] = useState('');
  const log = useRef<HTMLDivElement>(null);
  const follow = useRef(true);

  // Follow new text, unless the user has scrolled up to read.
  useLayoutEffect(() => {
    if (follow.current && log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [messages, partial, thinking, page, routine?.draft]);

  // On the chat page the reminder is already in the conversation.
  useEffect(() => {
    if (page === 'chat') setLastAlert('');
  }, [page, lastAlert, setLastAlert]);

  const submit = (event?: FormEvent) => {
    event?.preventDefault();
    const text = draft.trim();
    if (!text || thinking || !send({ type: 'text', text })) return;
    void player?.wake();
    follow.current = true;
    setPage('chat');
    setDraft('');
  };
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      submit();
    }
  };

  return (
    <div className={`app on-${page}`}>
      <Avatar state={listening ? 'listening' : thinking && !partial ? 'thinking' : 'idle'} player={player} />
      <main>
        <header>
          <h1>Kronos</h1>
          <nav>
            <button aria-pressed={page === 'chat'} onClick={() => setPage('chat')}>
              Chat
            </button>
            <button aria-pressed={page === 'routine'} onClick={() => setPage('routine')}>
              My routine
            </button>
            {phone && (
              <button aria-pressed={page === 'phone'} onClick={() => setPage('phone')}>
                Phone
              </button>
            )}
          </nav>
          {page === 'chat' && (
            <button onClick={() => send({ type: 'new' })} disabled={!connected || (!messages.length && !thinking)}>
              New chat
            </button>
          )}
        </header>
        {page === 'phone' && <PhonePage />}
        {page === 'routine' && routine && <RoutinePage routine={routine} change={send} />}
        <div
          className="log"
          hidden={page !== 'chat'}
          ref={log}
          role="log"
          aria-label="Conversation"
          tabIndex={0}
          onScroll={({ currentTarget: el }) => (follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40)}
        >
          {connected && !messages.length && !thinking && (
            <p className="empty">
              {routine?.items.length
                ? "Talk about anything, ask what's next, or change your routine."
                : 'Tell me about a usual day with times. For example: I wake at 7, work from 9 to 5 and go to bed at 11.'}
            </p>
          )}
          {messages.map((m) => (
            <div key={m.id} className={`message ${m.role}`}>
              {m.content}
              {m.source === 'cloud' && <small>Answered by {routine?.cloud.name ?? 'the cloud'}</small>}
              {m.stopped && <small>Stopped</small>}
            </div>
          ))}
          {thinking && <div className="message assistant">{partial || <span className="dots">Thinking</span>}</div>}
        </div>
        {page === 'chat' && setUp.length > 0 && (
          <button onClick={() => setPage('phone')}>Finish setting up "Hey Kronos" ({setUp.length} left)</button>
        )}
        {page === 'chat' && routine?.draft && !thinking && (
          <DraftCard draft={routine.draft} saved={routine.items} change={send} onEdit={() => setPage('routine')} />
        )}
        {page === 'chat' && routine?.cloud.on && (
          <p className="hint">
            {routine.cloud.problem ? `${routine.cloud.problem} ${phone ? 'Chat is off until it works again.' : 'The local model is answering.'}` : `Cloud chat is on (${routine.cloud.name}).`}
          </p>
        )}
        {page !== 'chat' && lastAlert && <p role="alert">{lastAlert}</p>}
        {player && !phone && <SoundPrompt player={player} />}
        <p className="status" role="status">
          {!connected ? 'Connecting to Kronos...' : error}
        </p>
        {phone && (
          <button
            className={listening ? 'talk on' : 'talk'}
            disabled={!connected || ears.state === 'understanding'}
            onClick={() => {
              if (listening) return phone!.stopListening();
              send({ type: 'stop' });
              setPage('chat');
              follow.current = true;
              phone!.listen();
            }}
          >
            {listening ? 'Listening... tap when done' : ears.state === 'understanding' ? 'One moment...' : 'Tap to talk'}
          </button>
        )}
        {player && !phone && (
          <TalkButton
            disabled={!connected}
            onStart={() => {
              send({ type: 'stop' });
              setError('');
              void player.wake();
              setPage('chat');
              follow.current = true;
            }}
            onListening={(on) => {
              setListening(on);
              micOpen.current = on;
            }}
            onSound={send}
            onProblem={setError}
          />
        )}
        <form onSubmit={submit}>
          <textarea
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={onKeyDown}
            rows={phone ? 1 : 2}
            maxLength={4000}
            placeholder="Type a message"
            aria-label="Message"
            autoFocus={!phone}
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
