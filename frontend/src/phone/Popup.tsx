import { useEffect, useRef, useState } from 'react';
import { Avatar } from '../avatar/Avatar';
import { useChat } from '../chat/useChat';
import { DraftCard } from '../routine/DraftCard';
import { phone, useEars } from './phone';

/** What comes up over other apps after "Hey Kronos". It listens, answers aloud, listens once more, and goes away when nothing is said. */
export function Popup() {
  const { messages, routine, partial, state, playing, player, connected, error, send } = useChat();
  const ears = useEars();
  const [before, setBefore] = useState<number | null>(null);
  const answered = useRef(false);

  // The conversation so far stays in the app. Only what is said here is shown.
  useEffect(() => {
    if (connected && before === null) setBefore(messages.at(-1)?.id ?? 0);
  }, [connected, before, messages]);
  const said = before === null ? [] : messages.filter((m) => m.id > before);
  const question = said.filter((m) => m.role === 'user').at(-1)?.content ?? ears.heard;
  const last = said.at(-1);
  const answer = partial || (last?.role === 'assistant' ? last.content : '');

  const quiet = connected && state === 'idle' && !playing;
  useEffect(() => {
    if (last?.role === 'assistant') answered.current = true;
  }, [last]);
  useEffect(() => {
    if (!quiet || !answered.current) return;
    // The voice arrives a moment after the text, so make sure it has really finished.
    const timer = setTimeout(() => {
      answered.current = false;
      phone!.listen();
    }, 700);
    return () => clearTimeout(timer);
  }, [quiet, last]);
  useEffect(() => {
    if (ears.state !== 'silence') return;
    const timer = setTimeout(() => phone!.close(), 600);
    return () => clearTimeout(timer);
  }, [ears]);

  const listening = ears.state === 'listening';
  return (
    <div className="popup">
      <Avatar state={listening ? 'listening' : state === 'thinking' && !partial ? 'thinking' : 'idle'} player={player} />
      <section aria-live="polite">
        {question && <p className="hint">{question}</p>}
        <p className="answer">
          {answer || (listening ? "I'm listening..." : state === 'thinking' || ears.state === 'understanding' ? 'One moment...' : ears.state === 'silence' ? "I didn't hear anything." : '')}
        </p>
        {error && <p className="status">{error}</p>}
        {routine?.draft && state !== 'thinking' && (
          <DraftCard draft={routine.draft} saved={routine.items} change={send} onEdit={() => phone!.openApp()} />
        )}
        <div className="actions">
          <button
            className={listening ? 'talk on' : 'talk'}
            onClick={() => {
              if (listening) return phone!.stopListening();
              answered.current = false;
              send({ type: 'stop' });
              phone!.listen();
            }}
          >
            {listening ? 'Listening... tap when done' : 'Tap to talk'}
          </button>
          <button onClick={() => phone!.openApp()}>Open the app</button>
          <button onClick={() => phone!.close()}>Close</button>
        </div>
      </section>
    </div>
  );
}
