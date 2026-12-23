import { useCallback, useEffect, useRef, useState } from 'react';
import type { CalendarChange, CloudChange, RoutineChange, RoutineState, VoiceChange } from '../routine/types';
import { popUp } from '../routine/PopUps';
import { phone, PhoneSocket } from '../phone/phone';
import { Player } from '../voice/player';

export type Message = { id: number; role: 'user' | 'assistant'; content: string; stopped: boolean; source: 'routine' | 'local' | 'cloud' | null };

type ServerMessage =
  | { type: 'history'; messages: Message[]; voice: boolean }
  | { type: 'message'; message: Message }
  | { type: 'alert'; message: Message; aloud: boolean }
  | { type: 'state'; state: 'idle' | 'thinking' | 'speaking' }
  | { type: 'token'; text: string }
  | { type: 'done'; message: Message | null }
  | ({ type: 'routine' } & RoutineState)
  | { type: 'error'; text: string };

type ClientMessage = { type: 'text'; text: string } | { type: 'stop' } | { type: 'new' } | RoutineChange | CalendarChange | CloudChange | VoiceChange | ArrayBuffer;

/** Keeps one WebSocket open to the backend, reconnecting when it drops. */
export function useChat() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [partial, setPartial] = useState('');
  const [state, setState] = useState<'idle' | 'thinking' | 'speaking'>('idle');
  const [player, setPlayer] = useState<Player | null>(null);
  const [playing, setPlaying] = useState(false);
  /** While the microphone is open, a reminder is shown but not spoken over the user. */
  const listening = useRef(false);
  const speaker = useRef<Player | null>(null);
  const [connected, setConnected] = useState(false);
  /** The newest message from before this page was opened. */
  const [before, setBefore] = useState<number | null>(null);
  const [error, setError] = useState('');
  const [lastAlert, setLastAlert] = useState('');
  const [routine, setRoutine] = useState<RoutineState | null>(null);
  const socket = useRef<WebSocket | PhoneSocket | null>(null);

  useEffect(() => {
    let closed = false;
    let retry = 0;
    const connect = () => {
      const ws = phone ? new PhoneSocket() : new WebSocket(`ws://${location.host}/ws`);
      ws.binaryType = 'arraybuffer';
      socket.current = ws;
      ws.onmessage = (event: { data: string | ArrayBuffer }) => {
        if (event.data instanceof ArrayBuffer) {
          speaker.current?.play(event.data);
          return;
        }
        const m: ServerMessage = JSON.parse(event.data);
        switch (m.type) {
          case 'history':
            setMessages(m.messages);
            setBefore((id) => id ?? m.messages.at(-1)?.id ?? 0);
            setPartial('');
            setError('');
            setConnected(true);
            if ((m.voice || phone) && !speaker.current) setPlayer((speaker.current = new Player(setPlaying)));
            break;
          case 'message':
            setMessages((all) => [...all, m.message]);
            break;
          case 'alert':
            setMessages((all) => [...all, m.message]);
            setLastAlert(m.message.content);
            if (m.aloud) {
              if (!listening.current) speaker.current?.expect();
              popUp(m.message.content);
            }
            break;
          case 'state':
            setState(m.state);
            if (m.state === 'thinking') speaker.current?.expect();
            break;
          case 'routine':
            setRoutine(m);
            break;
          case 'token':
            setPartial((text) => text + m.text);
            break;
          case 'done':
            setPartial('');
            setState('idle');
            if (m.message) setMessages((all) => [...all, m.message!]);
            break;
          case 'error':
            setError(m.text);
        }
      };
      ws.onclose = () => {
        if (closed) return;
        setConnected(false);
        setState('idle');
        retry = window.setTimeout(connect, 1500);
      };
    };
    connect();
    return () => {
      closed = true;
      clearTimeout(retry);
      socket.current?.close();
      speaker.current?.close();
      speaker.current = null;
    };
  }, []);

  // While it speaks, the phone must not take its voice for the user's.
  useEffect(() => phone?.playing(playing), [playing]);

  const send = useCallback((message: ClientMessage) => {
    if (socket.current?.readyState !== WebSocket.OPEN) return false;
    const sound = message instanceof ArrayBuffer;
    if (sound || !['routine', 'calendar', 'cloud', 'sarvam'].includes(message.type)) speaker.current?.halt();
    if (!sound && message.type === 'sarvam' && message.action === 'try') {
      void speaker.current?.wake();
      speaker.current?.expect();
    }
    if (sound || message.type !== 'stop') setError('');
    socket.current.send(sound ? message : JSON.stringify(message));
    return true;
  }, []);

  return { messages, before, listening, lastAlert, setLastAlert, routine, partial, state, playing, player, connected, error, setError, send };
}
