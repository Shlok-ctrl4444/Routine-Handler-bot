import { useCallback, useEffect, useRef, useState } from 'react';

export type Message = { id: number; role: 'user' | 'assistant'; content: string; stopped: boolean };

type ServerMessage =
  | { type: 'history'; messages: Message[] }
  | { type: 'message'; message: Message }
  | { type: 'state'; state: 'idle' | 'thinking' }
  | { type: 'token'; text: string }
  | { type: 'done'; message: Message | null }
  | { type: 'error'; text: string };

/** Keeps one WebSocket open to the backend, reconnecting when it drops. */
export function useChat() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [partial, setPartial] = useState('');
  const [thinking, setThinking] = useState(false);
  const [connected, setConnected] = useState(false);
  const [error, setError] = useState('');
  const socket = useRef<WebSocket | null>(null);

  useEffect(() => {
    let closed = false;
    let retry = 0;
    const connect = () => {
      const ws = new WebSocket(`ws://${location.host}/ws`);
      socket.current = ws;
      ws.onmessage = (event) => {
        const m: ServerMessage = JSON.parse(event.data);
        switch (m.type) {
          case 'history':
            setMessages(m.messages);
            setPartial('');
            setError('');
            setConnected(true);
            break;
          case 'message':
            setMessages((all) => [...all, m.message]);
            break;
          case 'state':
            setThinking(m.state === 'thinking');
            break;
          case 'token':
            setPartial((text) => text + m.text);
            break;
          case 'done':
            setPartial('');
            if (m.message) setMessages((all) => [...all, m.message!]);
            break;
          case 'error':
            setError(m.text);
        }
      };
      ws.onclose = () => {
        if (closed) return;
        setConnected(false);
        setThinking(false);
        retry = window.setTimeout(connect, 1500);
      };
    };
    connect();
    return () => {
      closed = true;
      clearTimeout(retry);
      socket.current?.close();
    };
  }, []);

  const send = useCallback((message: { type: 'text'; text: string } | { type: 'stop' } | { type: 'new' }) => {
    if (socket.current?.readyState !== WebSocket.OPEN) return false;
    if (message.type !== 'stop') setError('');
    socket.current.send(JSON.stringify(message));
    return true;
  }, []);

  return { messages, partial, thinking, connected, error, send };
}
