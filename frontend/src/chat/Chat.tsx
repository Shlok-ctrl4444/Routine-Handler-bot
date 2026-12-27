import { useCallback, useEffect, useLayoutEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react';
import { Avatar } from '../avatar/Avatar';
import type { Scene } from '../avatar/scene';
import type { Kind } from '../lock/code';
import { Lock } from '../lock/Lock';
import { DraftCard } from '../routine/DraftCard';
import { RoutinePage } from '../routine/RoutinePage';
import { Room } from '../room/Room';
import { SoundPrompt } from '../voice/SoundPrompt';
import { TalkButton } from '../voice/TalkButton';
import { Icon } from './Icon';
import { useChat } from './useChat';
import { Welcome } from './Welcome';

/** The same as the flash's time to its peak in style.css. */
const FLASH_MS = 1000;

export function Chat() {
  const { messages, listening: micOpen, lastAlert, setLastAlert, routine, partial, state, playing, player, connected, error, setError, send } = useChat();
  const [page, setPage] = useState<'chat' | 'routine'>('chat');
  const [listening, setListening] = useState(false);
  const thinking = state === 'thinking';
  const busy = state !== 'idle' || playing;
  const [draft, setDraft] = useState('');
  const [scene, setScene] = useState<Scene | null>(null);
  /** The reactor covers the page until it is turned. While it opens, the page is already on its way. */
  const [lock, setLock] = useState<'shut' | 'opening' | null>('shut');
  const [setup, setSetup] = useState<Kind | null>(null);
  const locked = lock !== null;
  const box = useRef<HTMLTextAreaElement>(null);
  const log = useRef<HTMLDivElement>(null);
  const follow = useRef(true);

  // Follow new text, unless the user has scrolled up to read.
  useLayoutEffect(() => {
    if (follow.current && log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [messages, partial, thinking, page, routine?.draft]);

  const shut = (choosing: Kind | null) => {
    scene?.setLocked(true);
    setSetup(choosing);
    setLock('shut');
  };
  const open = useCallback(() => {
    setLock('opening');
    if (scene) scene.reactor.drive = 1.5;
    void player?.wake(); // turning the reactor counts as the tap that sound needs
    // The page changes at the brightest moment of the flash.
    setTimeout(() => {
      setLock(null);
      setSetup(null);
      scene?.setLocked(false);
      box.current?.focus();
    }, FLASH_MS);
  }, [scene, player]);

  // On the chat page the reminder is already in the conversation.
  useEffect(() => {
    if (page === 'chat') setLastAlert('');
  }, [page, lastAlert, setLastAlert]);

  const say = (text: string) => {
    if (!text || thinking || !send({ type: 'text', text })) return false;
    void player?.wake();
    follow.current = true;
    setPage('chat');
    return true;
  };
  const submit = (event?: FormEvent) => {
    event?.preventDefault();
    if (say(draft.trim())) setDraft('');
  };
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      submit();
    }
  };

  const empty = !messages.length && !thinking;
  const cloud = routine?.cloud;
  const mood = !connected
    ? 'Connecting...'
    : listening
      ? 'Listening'
      : thinking && !partial
        ? 'Thinking'
        : playing
          ? 'Speaking'
          : cloud?.on
            ? `${cloud.name} cloud`
            : 'On this computer';
  const hint = listening ? 'Listening, let go to send' : player ? 'Type, or hold the mic' : 'Type a message';
  // With text in the box, the round button sends it instead.
  const typed = !listening && !!draft.trim();

  return (
    <div className={`app on-${page}${empty ? ' fresh' : ''}${locked ? ' locked' : ''}`}>
      <Room />
      <Avatar state={listening ? 'listening' : thinking && !partial ? 'thinking' : 'idle'} player={player} locked={locked} onScene={setScene} />
      {locked && <Lock key={setup} scene={scene} setup={setup} onSetup={setSetup} onOpen={open} />}
      <div className={lock === 'opening' ? 'flash on' : 'flash'} />
      <main inert={locked}>
        <header>
          <div>
            <h1>Kronos</h1>
            <p className={listening || playing || thinking ? 'mood live' : connected ? 'mood' : 'mood off'}>{mood}</p>
          </div>
          {page === 'chat' && (
            <button className="round" aria-label="New chat" title="New chat" onClick={() => send({ type: 'new' })} disabled={!connected || empty}>
              <Icon name="new" />
            </button>
          )}
        </header>
        <nav>
          <button aria-pressed={page === 'chat'} onClick={() => setPage('chat')}>
            <Icon name="chat" />
            Chat
          </button>
          <button aria-pressed={page === 'routine'} onClick={() => setPage('routine')}>
            <Icon name="routine" />
            My routine
          </button>
        </nav>
        {page === 'routine' && routine && <RoutinePage routine={routine} change={send} onLock={shut} />}
        <div
          className="log"
          hidden={page !== 'chat'}
          ref={log}
          role="log"
          aria-label="Conversation"
          tabIndex={0}
          onScroll={({ currentTarget: el }) => (follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40)}
        >
          {connected && empty && (
            <Welcome
              routine={routine}
              ask={say}
              fill={(text) => {
                setDraft(text);
                box.current?.focus();
              }}
            />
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
        {page === 'chat' && routine?.draft && !thinking && (
          <DraftCard draft={routine.draft} saved={routine.items} change={send} onEdit={() => setPage('routine')} />
        )}
        {page === 'chat' && cloud?.on && cloud.problem && (
          <p className="hint">
            {cloud.problem} The local model is answering.
          </p>
        )}
        {page !== 'chat' && lastAlert && <p role="alert">{lastAlert}</p>}
        {player && <SoundPrompt player={player} />}
        <p className="status" role="status">
          {connected && error}
        </p>
        <form onSubmit={submit} className="composer">
          <div className="field">
            <textarea
              ref={box}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={onKeyDown}
              rows={1}
              maxLength={4000}
              placeholder={hint}
              aria-label="Message"
            />
            {busy && (
              <button type="button" className="round stop" aria-label="Stop" title="Stop" onClick={() => send({ type: 'stop' })}>
                <Icon name="stop" />
              </button>
            )}
          </div>
          {player && (
            <TalkButton
              hidden={typed}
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
          {(typed || !player) && (
            <button className="orb" aria-label="Send" title="Send" disabled={!connected || thinking || !draft.trim()}>
              <Icon name="send" />
            </button>
          )}
        </form>
      </main>
    </div>
  );
}
