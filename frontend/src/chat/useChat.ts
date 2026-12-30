import { useCallback, useEffect, useRef, useState } from 'react';
import type { CalendarChange, CloudChange, RoutineChange, RoutineState, VoiceChange } from '../routine/types';
import { popUp } from '../routine/PopUps';
import type { AppoloState, MemoryChange, MemoryDetails } from '../appolo/types';
import type { Who } from '../avatar/scene';
import type { Gem } from '../dynamis/gems';
import { calledFor, phone, PhoneSocket } from '../phone/phone';
import { Player } from '../voice/player';

export type Message = { id: number; role: 'user' | 'assistant'; content: string; stopped: boolean; /** Seconds until the answer began, when it was given on this page. */ took?: number; source: 'routine' | 'rules' | 'local' | 'cloud' | null };

/** What is going on. The middle three are APPOLO's steps. */
export type Step = 'idle' | 'thinking' | 'extracting' | 'saving' | 'retrieving' | 'speaking';

type ServerMessage =
  | { type: 'history'; who: Who; messages: Message[]; voice: boolean }
  | { type: 'companion' | 'voice'; who: Who }
  | ({ type: 'appolo' } & AppoloState)
  | ({ type: 'memory' } & MemoryDetails)
  | { type: 'gems'; gems: Gem[] }
  | { type: 'message'; who: Who; message: Message }
  | { type: 'alert'; message: Message; aloud: boolean }
  | { type: 'state'; state: Step }
  | { type: 'token'; text: string }
  | { type: 'done'; who: Who; message: Message | null }
  | ({ type: 'routine' } & RoutineState)
  | { type: 'error'; text: string };

type ClientMessage = { type: 'text'; text: string } | { type: 'stop' } | { type: 'new' } | RoutineChange | CalendarChange | CloudChange | VoiceChange | { type: 'companion'; who: Who } | MemoryChange | ArrayBuffer;

/** Keeps one WebSocket open to the backend, reconnecting when it drops. */
export function useChat() {
  /** Each companion has a conversation of his own. */
  const [chats, setChats] = useState<Record<Who, Message[]>>({ kronos: [], appolo: [] });
  const [who, setWho] = useState<Who>(calledFor);
  const onStage = useRef<Who>(calledFor);
  const [appolo, setAppolo] = useState<AppoloState | null>(null);
  const [details, setDetails] = useState<MemoryDetails | null>(null);
  const [gems, setGems] = useState<Gem[] | null>(null);
  const [partial, setPartial] = useState('');
  const [state, setState] = useState<Step>('idle');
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
    let asked = 0;
    let took: number | undefined;
    const show = (of: Who, change: (all: Message[]) => Message[]) => setChats((chats) => ({ ...chats, [of]: change(chats[of]) }));
    const connect = () => {
      const ws = phone ? new PhoneSocket() : new WebSocket(`ws://${location.host}/ws`);
      ws.binaryType = 'arraybuffer';
      socket.current = ws;
      let settled = false; // whether this connection has said who is on the stage
      ws.onmessage = (event: { data: string | ArrayBuffer }) => {
        if (event.data instanceof ArrayBuffer) {
          speaker.current?.play(event.data);
          return;
        }
        const m: ServerMessage = JSON.parse(event.data);
        switch (m.type) {
          case 'history':
            show(m.who, () => m.messages);
            if (m.who === onStage.current) setBefore((id) => id ?? m.messages.at(-1)?.id ?? 0);
            setPartial('');
            setError('');
            setConnected(true);
            // The connection was lost while APPOLO was here, so bring him back.
            if (m.who === 'kronos' && onStage.current === 'appolo' && !settled) ws.send(JSON.stringify({ type: 'companion', who: 'appolo' }));
            if ((m.voice || phone) && !speaker.current) setPlayer((speaker.current = new Player(setPlaying)));
            break;
          case 'companion':
            onStage.current = m.who;
            settled = true;
            setWho(m.who);
            break;
          case 'voice':
            speaker.current?.sound(m.who);
            break;
          case 'appolo':
            setAppolo(m);
            break;
          case 'memory':
            setDetails(m);
            break;
          case 'gems':
            setGems(m.gems);
            break;
          case 'message':
            show(m.who, (all) => [...all, m.message]);
            break;
          case 'alert':
            show('kronos', (all) => [...all, m.message]);
            setLastAlert(m.message.content);
            if (m.aloud) {
              if (!listening.current) speaker.current?.expect();
              popUp(m.message.content);
            }
            break;
          case 'state':
            setState(m.state);
            if (m.state === 'thinking') {
              asked = performance.now();
              took = undefined;
            }
            if (m.state === 'thinking') speaker.current?.expect();
            break;
          case 'routine':
            setRoutine(m);
            break;
          case 'token':
            took ??= (performance.now() - asked) / 1000;
            setPartial((text) => text + m.text);
            break;
          case 'done':
            setPartial('');
            setState('idle');
            if (m.message) {
              const message = { ...m.message, took: asked ? (took ?? (performance.now() - asked) / 1000) : undefined };
              asked = 0;
              show(m.who, (all) => [...all, message]);
            }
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
    if (sound || !['routine', 'calendar', 'cloud', 'sarvam', 'memory'].includes(message.type)) speaker.current?.halt();
    if (!sound && (message.type === 'sarvam' || message.type === 'memory') && message.action === 'try') {
      void speaker.current?.wake();
      speaker.current?.expect();
    }
    if (sound || message.type !== 'stop') setError('');
    socket.current.send(sound ? message : JSON.stringify(message));
    return true;
  }, []);

  return { messages: chats[who], who, appolo, details, gems, before, listening, lastAlert, setLastAlert, routine, partial, state, playing, player, connected, error, setError, send };
}
