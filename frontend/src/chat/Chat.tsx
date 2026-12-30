import { useCallback, useEffect, useLayoutEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react';
import { Avatar } from '../avatar/Avatar';
import type { Scene, Who } from '../avatar/scene';
import { Greeting } from '../appolo/Greeting';
import { MemoryPage } from '../appolo/MemoryPage';
import type { Kind } from '../lock/code';
import { Lock, useLockWhenAway } from '../lock/Lock';
import { phone, useEars, usePhone } from '../phone/phone';
import { missing, PhonePage } from '../phone/PhonePage';
import { DraftCard } from '../routine/DraftCard';
import { RoutinePage } from '../routine/RoutinePage';
import { Room } from '../room/Room';
import { SoundPrompt } from '../voice/SoundPrompt';
import { TalkButton } from '../voice/TalkButton';
import { Icon, MicIcon } from './Icon';
import { useChat } from './useChat';
import { Welcome } from './Welcome';

/** Where the character's picture will be when the lock is gone, seen from where it is now. */
function whereAfter() {
  const app = document.querySelector('.app')!;
  const picture = app.querySelector('.avatar')!;
  const lock = app.querySelector<HTMLElement>('.lock');
  const now = picture.getBoundingClientRect();
  if (lock) lock.hidden = true;
  app.classList.remove('locked');
  const next = picture.getBoundingClientRect();
  app.classList.add('locked');
  if (lock) lock.hidden = false;
  return { x: next.x - now.x, y: next.y - now.y, w: next.width, h: next.height };
}
const NAMES: Record<Who, string> = { kronos: 'Kronos', appolo: 'APPOLO' };
const STEPS = { thinking: 'Thinking', extracting: 'Understanding', saving: 'Saving', retrieving: 'Looking it up' };

export function Chat() {
  const { messages, who, appolo, details, listening: micOpen, lastAlert, setLastAlert, routine, partial, state, playing, player, connected, error, setError, send } = useChat();
  const [page, setPage] = useState<'chat' | 'routine' | 'memories' | 'phone'>('chat');
  const [holding, setListening] = useState(false);
  const ears = useEars();
  const listening = holding || ears.state === 'listening';
  const setUp = missing(usePhone());
  const thinking = state !== 'idle' && state !== 'speaking';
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
  useLockWhenAway(() => lock === null && shut(null));
  const open = useCallback(() => {
    setLock('opening');
    const wait = scene?.unlock(whereAfter()) ?? 300;
    void player?.wake(); // turning the reactor counts as the tap that sound needs
    // The page comes when the camera has arrived at him.
    setTimeout(() => {
      setLock(null);
      setSetup(null);
      scene?.setLocked(false);
      if (!phone) box.current?.focus();
    }, wait);
  }, [scene, player]);

  // On the chat page the reminder is already in the conversation.
  useEffect(() => {
    if (page === 'chat' && who === 'kronos') setLastAlert('');
  }, [page, who, lastAlert, setLastAlert]);

  // "Hey Appolo" can change who is here, so the page follows.
  useEffect(() => setPage((page) => (page === (who === 'appolo' ? 'routine' : 'memories') ? 'chat' : page)), [who]);
  const bring = (next: Who) => {
    if (next === who || !send({ type: 'companion', who: next })) return;
    setDraft('');
    follow.current = true;
  };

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
        ? STEPS[state]
        : playing
          ? 'Speaking'
          : (who === 'appolo' ? appolo?.cloud && appolo.connected : cloud?.on)
            ? `${cloud?.name ?? 'Groq'} cloud`
            : phone
              ? 'On this phone'
              : 'On this computer';
  const talkHint = phone ? 'tap the mic' : 'hold the mic';
  const hint = listening ? (phone ? 'Listening, tap when done' : 'Listening, let go to send') : phone || player ? `Type, or ${talkHint}` : 'Type a message';
  // With text in the box, the round button sends it instead.
  const typed = !listening && !!draft.trim();

  return (
    <div className={`app on-${page}${empty ? ' fresh' : ''}${locked ? ' locked' : ''} with-${who}`}>
      <Room />
      <Avatar who={who} state={listening ? 'listening' : thinking && !partial ? state : error && who === 'appolo' ? 'error' : 'idle'} player={player} locked={locked} onScene={setScene} />
      {locked && <Lock key={setup} scene={scene} setup={setup} onSetup={setSetup} onOpen={open} />}
      <main inert={locked}>
        <header>
          <div>
            <h1 className="who">
              {(['kronos', 'appolo'] as const).map((name) => (
                <button key={name} aria-pressed={who === name} disabled={!connected} onClick={() => bring(name)}>
                  {NAMES[name]}
                </button>
              ))}
            </h1>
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
          {who === 'kronos' ? (
            <button aria-pressed={page === 'routine'} onClick={() => setPage('routine')}>
              <Icon name="routine" />
              My routine
            </button>
          ) : (
            <button aria-pressed={page === 'memories'} onClick={() => setPage('memories')}>
              <Icon name="memories" />
              Memories
            </button>
          )}
          {phone && (
            <button aria-pressed={page === 'phone'} onClick={() => setPage('phone')}>
              <Icon name="phone" />
              Phone
            </button>
          )}
        </nav>
        {page === 'phone' && <PhonePage />}
        {page === 'routine' && routine && <RoutinePage routine={routine} change={send} onLock={shut} />}
        {page === 'memories' && appolo && (
          <MemoryPage
            appolo={appolo}
            details={details}
            change={send}
            voices={!!player}
            onKey={() => {
              bring('kronos');
              setPage('routine');
            }}
          />
        )}
        <div
          className="log"
          hidden={page !== 'chat'}
          ref={log}
          role="log"
          aria-label="Conversation"
          tabIndex={0}
          onScroll={({ currentTarget: el }) => (follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40)}
        >
          {connected && empty && who === 'appolo' && (
            <Greeting
              appolo={appolo}
              ask={say}
              fill={(text) => {
                setDraft(text);
                box.current?.focus();
              }}
            />
          )}
          {connected && empty && who === 'kronos' && (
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
              {m.source === 'cloud' && <small>{who === 'appolo' ? 'Understood by' : 'Answered by'} {routine?.cloud.name ?? 'the cloud'}</small>}
              {m.stopped && <small>Stopped</small>}
            </div>
          ))}
          {thinking && <div className="message assistant">{partial || <span className="dots">{STEPS[state as keyof typeof STEPS]}</span>}</div>}
        </div>
        {page === 'chat' && setUp.length > 0 && (
          <button className="notice" onClick={() => setPage('phone')}>Finish setting up the wake words ({setUp.length} left)</button>
        )}
        {page === 'chat' && who === 'kronos' && routine?.draft && !thinking && (
          <DraftCard draft={routine.draft} saved={routine.items} change={send} onEdit={() => setPage('routine')} />
        )}
        {page === 'chat' && (who === 'appolo' ? appolo?.cloud : cloud?.on) && cloud?.problem && (
          <p className="hint">
            {cloud.problem} {who === 'appolo' ? `I understand what I can on this ${phone ? 'phone' : 'computer'}.` : phone ? 'Chat is off until it works again.' : 'The local model is answering.'}
          </p>
        )}
        {(page !== 'chat' || who === 'appolo') && lastAlert && <p role="alert">{lastAlert}</p>}
        {player && !phone && <SoundPrompt player={player} />}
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
          {phone && (
            <button
              type="button"
              className={listening ? 'orb on' : 'orb'}
              hidden={typed}
              disabled={!connected || ears.state === 'understanding'}
              aria-label={listening ? 'Listening, tap when done' : ears.state === 'understanding' ? 'One moment' : 'Tap to talk'}
              onClick={() => {
                if (listening) return phone!.stopListening();
                send({ type: 'stop' });
                setPage('chat');
                follow.current = true;
                phone!.listen();
              }}
            >
              <MicIcon on={listening} />
            </button>
          )}
          {player && !phone && (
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
          {(typed || (!phone && !player)) && (
            <button className="orb" aria-label="Send" title="Send" disabled={!connected || thinking || !draft.trim()}>
              <Icon name="send" />
            </button>
          )}
        </form>
      </main>
    </div>
  );
}
