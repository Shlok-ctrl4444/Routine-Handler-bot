import type { RoutineState } from '../routine/types';

const EXAMPLE = 'I wake at 7, work from 9 to 5 and go to bed at 11';

type Props = { routine: RoutineState | null; ask: (text: string) => void; fill: (text: string) => void };

/** What an empty chat shows: a greeting and things to tap. */
export function Welcome({ routine, ask, fill }: Props) {
  const hour = new Date().getHours();
  const greeting = hour < 5 ? 'Hello' : hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening';
  const name = routine?.settings.name.trim();
  const known = !!routine?.items.length;
  return (
    <div className="welcome">
      <h2>{name ? `${greeting}, ${name}` : greeting}</h2>
      <p>{known ? "Talk about anything, ask what's next, or change your routine." : 'Tell me about a usual day with times, and I will plan around it.'}</p>
      <div className="chips">
        {known ? (
          ["What's next?", "What's my day look like?", 'How was my week?'].map((text) => (
            <button key={text} onClick={() => ask(text)}>
              {text}
            </button>
          ))
        ) : (
          <button onClick={() => fill(EXAMPLE)}>Try: "{EXAMPLE}"</button>
        )}
      </div>
    </div>
  );
}
