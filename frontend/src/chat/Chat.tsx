import { Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react';
import { Avatar } from '../avatar/Avatar';
import type { Scene, Who } from '../avatar/scene';
import { Greeting } from '../appolo/Greeting';
import { MemoryPage } from '../appolo/MemoryPage';
import { Dynamis } from '../dynamis/Dynamis';
import type { Finger } from '../dynamis/gems';
import type { Kind } from '../lock/code';
import { Lock, useLockWhenAway } from '../lock/Lock';
import { phone, useEars, usePhone } from '../phone/phone';
import { missing, PhonePage } from '../phone/PhonePage';
import { DraftCard } from '../routine/DraftCard';
import { RoutinePage } from '../routine/RoutinePage';
import { PAGES } from '../skills/pages';
import { SoundPrompt } from '../voice/SoundPrompt';
import { TalkButton } from '../voice/TalkButton';
import { Waveform } from '../voice/Waveform';
import { TORCH, TorchCard } from '../phone/TorchCard';
import { Context } from './Context';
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
  // On a phone's other pages he isn't shown, so he stays where he is.
  if (!next.width || !next.height) return { x: 0, y: 0, w: now.width, h: now.height };
  return { x: next.x - now.x, y: next.y - now.y, w: next.width, h: next.height };
}
/** The stone's light needs this long to reach the heart, and then its skill opens. */
const WAKE_MS = 1100;
const NAMES: Record<Who, string> = { kronos: 'KRONOS', appolo: 'APOLLO' };
/** Beginnings of things to say, behind the plus. */
const STARTS: Record<Who, string[]> = {
  kronos: ['Remind me to ', 'I need to ', 'Add to my routine: ', 'Save in Appolo that '],
  appolo: ['Remember that ', 'What do you know about ', 'Forget that '],
};
const STEPS = { thinking: 'Thinking', extracting: 'Understanding', saving: 'Saving', retrieving: 'Looking it up' };

export function Chat() {
  const { messages, who, appolo, details, gems, listening: micOpen, lastAlert, setLastAlert, routine, partial, state, playing, player, connected, error, setError, send } = useChat();
  const [page, setPage] = useState<'chat' | 'routine' | 'memories' | 'phone' | 'dynamis'>('chat');
  const [gem, setGem] = useState<Finger | null>(null);
  /** The skill whose page covers this one. */
  const [skill, setSkill] = useState<string | null>(null);
  const [handProblem, setHandProblem] = useState('');
  const [holding, setListening] = useState(false);
  const ears = useEars();
  const listening = holding || ears.state === 'listening';
  const device = usePhone();
  const setUp = missing(device);
  const [starts, setStarts] = useState(false);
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

  // Dynamis rises beside whoever is here while its page is open.
  const raised = page === 'dynamis';
  useEffect(() => {
    if (!scene) return;
    let left = false;
    setHandProblem('');
    scene.setGauntlet(raised, (finger) => setGem((now) => (now === finger ? null : finger))).then(
      () => !left && scene.setGem(gemNow.current),
      () => !left && setHandProblem('The hand could not be loaded, but the stones below still work.'),
    );
    return () => void (left = true);
  }, [scene, raised]);
  const gemNow = useRef(gem);
  gemNow.current = gem;
  useEffect(() => {
    if (!raised) setGem(null);
  }, [raised]);
  useEffect(() => {
    scene?.setGem(gem);
    const next = gems?.find((g) => g.finger === gem);
    if (!next?.ready || !next.skill || !PAGES[next.skill.id]) return;
    const { id } = next.skill;
    const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
    const timer = setTimeout(() => setSkill(id), scene && !calm ? WAKE_MS : 0);
    return () => clearTimeout(timer);
  }, [scene, gem, gems]);
  const Skill = skill && PAGES[skill];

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
  const steps = thinking && !partial ? STEPS[state] : null;
  const mood = connected ? 'Online and ready' : 'Connecting...';
  const doing = !connected ? 'Offline' : listening ? 'Listening' : steps ? 'Thinking' : busy ? 'Speaking' : 'Idle';
  const onCloud = who === 'appolo' ? appolo?.cloud && appolo.connected : cloud?.on;
  const torch = phone ? device?.torch : undefined;
  const hint = listening ? (phone ? 'Listening, tap when done' : 'Listening, let go to send') : phone || player ? `Or type to ${who === 'appolo' ? 'Apollo' : 'Kronos'}...` : 'Type a message';
  // With text in the box, the round button sends it instead.
  const typed = !listening && !!draft.trim();
  const fill = (text: string) => {
    setPage('chat');
    setStarts(false);
    setDraft(text);
    requestAnimationFrame(() => {
      box.current?.focus();
      box.current?.setSelectionRange(text.length, text.length);
    });
  };
  /** Starts listening on the phone, or ends it. */
  const talk = () => {
    if (listening) return phone!.stopListening();
    send({ type: 'stop' });
    setPage('chat');
    follow.current = true;
    phone!.listen();
  };
  const waveHint = listening
    ? phone ? 'Listening. Tap when done' : 'Listening. Let go to send'
    : playing || state === 'speaking' || partial ? 'Tap to interrupt' : busy ? 'Tap to cancel' : phone ? 'Tap to talk' : player ? 'Hold the button to talk' : '';
  const lastTorch = messages.filter((m) => m.role === 'assistant' && TORCH.test(m.content)).at(-1)?.id;
  const chips: { icon: Parameters<typeof Icon>[0]['name']; label: string; lit?: boolean; run: () => void }[] = [
    ...(torch === undefined ? [] : [{ icon: 'torch' as const, label: `Torch: ${torch ? 'On' : 'Off'}`, lit: torch, run: () => phone!.torch(!torch) }]),
    ...(who === 'kronos'
      ? [
          { icon: 'routine' as const, label: 'Routine', run: () => setPage('routine') },
          ...(phone
            ? [
                { icon: 'phone' as const, label: 'Phone', run: () => setPage('phone') },
                { icon: 'timer' as const, label: 'Timer', run: () => fill('Set a timer for 5 minutes') },
              ]
            : []),
          { icon: 'next' as const, label: "What's next?", run: () => void say("What's next?") },
          { icon: 'chat' as const, label: 'My day', run: () => void say("What's my day look like?") },
        ]
      : [
          { icon: 'memories' as const, label: 'Memories', run: () => setPage('memories') },
          { icon: 'next' as const, label: "Today's plans", run: () => void say('What are my plans for today?') },
          { icon: 'chat' as const, label: 'About me', run: () => void say('What do you remember about me?') },
        ]),
  ];

  return (
    <div className={`app on-${page}${empty ? ' fresh' : ''}${locked ? ' locked' : ''}${skill && !locked ? ' skilled' : ''} with-${who}`}>
      <Avatar who={who} state={listening ? 'listening' : thinking && !partial ? state : error && who === 'appolo' ? 'error' : 'idle'} player={player} locked={locked} onScene={setScene} />
      {locked && <Lock key={setup} scene={scene} setup={setup} onSetup={setSetup} onOpen={open} />}
      {Skill && (
        <div className="skill" hidden={locked}>
          <Suspense fallback={<p className="hint">Opening...</p>}>
            <Skill
              onClose={() => {
                setSkill(null);
                setGem(null);
              }}
            />
          </Suspense>
        </div>
      )}
      <main inert={locked || !!skill}>
        <header>
          <div>
            <h1 className="who">
              {(['kronos', 'appolo'] as const).map((name) => (
                <button key={name} aria-pressed={who === name} disabled={!connected} onClick={() => bring(name)}>
                  {NAMES[name]}
                </button>
              ))}
            </h1>
            <p className={connected ? 'mood' : 'mood off'}>{mood}</p>
          </div>
          <button className="round" aria-label="New chat" title="New chat" onClick={() => { setPage('chat'); send({ type: 'new' }); }} disabled={!connected || empty}>
            <Icon name="new" />
          </button>
          {phone && who === 'kronos' ? (
            <button className="round" aria-label="Call a contact" title="Call a contact" onClick={() => (device?.contacts ? fill('Call ') : phone!.ask('contacts'))}>
              <Icon name="person" />
            </button>
          ) : (
            <button className="round" aria-label="About you" title="About you" onClick={() => setPage(who === 'kronos' ? 'routine' : 'memories')}>
              <Icon name="person" />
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
              My Routine
            </button>
          ) : (
            <button aria-pressed={page === 'memories'} onClick={() => setPage('memories')}>
              <Icon name="memories" />
              Memories
            </button>
          )}
          <button aria-pressed={raised} onClick={() => setPage('dynamis')}>
            <Icon name="hand" />
            Dynamis
          </button>
          {phone && (
            <button aria-pressed={page === 'phone'} onClick={() => setPage('phone')}>
              <Icon name="phone" />
              Phone
            </button>
          )}
        </nav>
        <Context routine={routine} torch={torch} model={onCloud ? (cloud?.name ?? 'Groq') : 'Local'} doing={doing} />
        <button className="wave" disabled={!connected || (!busy && !phone)} onClick={() => (busy && !listening ? send({ type: 'stop' }) : talk())}>
          <Waveform mode={listening ? 'listening' : playing ? 'speaking' : steps ? 'thinking' : 'idle'} player={player} />
          <span>{waveHint}</span>
        </button>
        <div className="side">
        {page === 'phone' && <PhonePage />}
        {raised && <Dynamis gems={gems} chosen={gem} problem={handProblem} onChoose={setGem} />}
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
              fill={fill}
            />
          )}
          {connected && empty && who === 'kronos' && (
            <Welcome
              routine={routine}
              ask={say}
              fill={fill}
            />
          )}
          {messages.map((m) => phone && m.role === 'assistant' && TORCH.test(m.content) ? (
            <TorchCard key={m.id} said={m.content === 'Torch on.'} now={m.id === lastTorch ? torch : undefined} />
          ) : (
            <div key={m.id} className={`message ${m.role}`}>
              {m.content}
              {m.source === 'cloud' && <small>{who === 'appolo' ? 'Understood by' : 'Answered by'} {routine?.cloud.name ?? 'the cloud'}{m.took !== undefined && ` • ${m.took.toFixed(1)}s`}</small>}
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
        {page === 'chat' && (
          <div className="quick" role="group" aria-label="Quick actions">
            {starts
              ? STARTS[who].map((text) => (
                  <button key={text} onClick={() => fill(text)}>{text.trim()}...</button>
                ))
              : chips.map((c) => (
                  <button key={c.icon} className={c.lit ? 'lit' : undefined} onClick={c.run} disabled={!connected}>
                    <Icon name={c.icon} />
                    {c.label}
                  </button>
                ))}
          </div>
        )}
        <form onSubmit={submit} className="composer">
          <div className="field">
            <button type="button" className="round plus" aria-label="Things to say" title="Things to say" aria-expanded={starts} onClick={() => setStarts(!starts)}>
              <Icon name="new" />
            </button>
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
              onClick={talk}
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
        </div>
      </main>
    </div>
  );
}
