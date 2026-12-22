import { useEffect, useRef, useState, type KeyboardEvent } from 'react';
import { record } from './recorder';

type Props = {
  disabled: boolean;
  onStart: () => void;
  onListening: (listening: boolean) => void;
  onSound: (sound: ArrayBuffer) => void;
  onProblem: (text: string) => void;
};

export function TalkButton({ disabled, onStart, onListening, onSound, onProblem }: Props) {
  const held = useRef(false);
  const recording = useRef<Awaited<ReturnType<typeof record>> | null>(null);
  const [on, setOn] = useState(false);

  useEffect(() => () => recording.current?.cancel(), []);
  const show = (listening: boolean) => {
    setOn(listening);
    onListening(listening);
  };

  const begin = async () => {
    if (held.current || recording.current || disabled) return;
    held.current = true;
    onStart();
    try {
      const started = await record();
      if (!held.current) {
        // Released while the browser was still asking for permission.
        started.cancel();
        return onProblem('Microphone ready. Hold the button while you speak.');
      }
      recording.current = started;
      show(true);
    } catch {
      held.current = false;
      onProblem('Allow the microphone for this page, then hold the button again.');
    }
  };
  const end = async () => {
    held.current = false;
    const started = recording.current;
    if (!started) return;
    recording.current = null;
    show(false);
    try {
      onSound(await started.stop());
    } catch {
      onProblem('That was too short. Hold the button while you speak.');
    }
  };
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key !== ' ' && event.key !== 'Enter') return;
    event.preventDefault();
    if (!event.repeat) void begin();
  };

  return (
    <button
      type="button"
      className={on ? 'talk on' : 'talk'}
      disabled={disabled}
      onPointerDown={(event) => {
        event.currentTarget.setPointerCapture(event.pointerId);
        void begin();
      }}
      onPointerUp={end}
      onPointerCancel={end}
      onKeyDown={onKeyDown}
      onKeyUp={end}
      onBlur={end}
    >
      {on ? 'Listening... let go to send' : 'Hold to talk'}
    </button>
  );
}
