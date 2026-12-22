import { useCallback, useEffect, useRef, useState } from 'react';
import { Player } from '../voice/player';

export type Message = { id: number; role: 'user' | 'assistant'; content: string; stopped: boolean };

type ServerMessage =
  | { type: 'history'; messages: Message[]; voice: boolean }
  | { type: 'message'; message: Message }
  | { type: 'state'; state: 'idle' | 'thinking' | 'speaking' }
  | { type: 'token'; text: string }
  | { type: 'done'; message: Message | null }
  | { type: 'error'; text: string };

/** Keeps one WebSocket open to the backend, reconnecting when it drops. */
export function useChat() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [partial, setPartial] = useState('');
  const [state, setState] = useState<'idle' | 'thinking' | 'speaking'>('idle');
  const [player, setPlayer] = useState<Player | null>(null);
  const [playing, setPlaying] = useState(false);
  const speaker = useRef<Player | null>(null);
  const [connected, setConnected] = useState(false);
  const [error, setError] = useState('');
  const socket = useRef<WebSocket | null>(null);

  useEffect(() => {
    let closed = false;
    let retry = 0;
    const connect = () => {
      const ws = new WebSocket(`ws://${location.host}/ws`);
      ws.binaryType = 'arraybuffer';
      socket.current = ws;
      ws.onmessage = (event) => {
        if (event.data instanceof ArrayBuffer) {
          speaker.current?.play(event.data);
          return;
        }
        const m: ServerMessage = JSON.parse(event.data);
        switch (m.type) {
          case 'history':
            setMessages(m.messages);
            setPartial('');
            setError('');
            setConnected(true);
            if (m.voice && !speaker.current) setPlayer((speaker.current = new Player(setPlaying)));
            break;
          case 'message':
            setMessages((all) => [...all, m.message]);
            break;
          case 'state':
            setState(m.state);
            if (m.state === 'thinking') speaker.current?.expect();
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

  const send = useCallback((message: { type: 'text'; text: string } | { type: 'stop' } | { type: 'new' } | ArrayBuffer) => {
    if (socket.current?.readyState !== WebSocket.OPEN) return false;
    speaker.current?.halt();
    if (message instanceof ArrayBuffer) {
      setError('');
      socket.current.send(message);
      return true;
    }
    if (message.type !== 'stop') setError('');
    socket.current.send(JSON.stringify(message));
    return true;
  }, []);

  return { messages, partial, state, playing, player, connected, error, setError, send };
}
