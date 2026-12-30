import type { AppoloState } from './types';

type Props = { appolo: AppoloState | null; ask: (text: string) => void; fill: (text: string) => void };

/** What APPOLO's empty chat shows. */
export function Greeting({ appolo, ask, fill }: Props) {
  const known = appolo?.memories.filter((m) => m.status === 'active').length ?? 0;
  return (
    <div className="welcome">
      <h2>I'm APOLLO, your memory</h2>
      <p>
        {appolo?.problem ||
          (known
            ? `I'm keeping ${known} ${known === 1 ? 'memory' : 'memories'} for you. Ask me about them, or tell me something new.`
            : 'Tell me what to remember. I keep what you mean, with its dates, names and reasons, and give it back when you ask.')}
      </p>
      <div className="chips">
        {known ? (
          ['What are my plans for today?', 'What do you remember about me?', 'Do I have any conflicting preferences?'].map((text) => (
            <button key={text} onClick={() => ask(text)}>
              {text}
            </button>
          ))
        ) : (
          <button onClick={() => fill('Remember that my laptop has 16GB RAM')}>Try: "Remember that my laptop has 16GB RAM"</button>
        )}
      </div>
    </div>
  );
}
