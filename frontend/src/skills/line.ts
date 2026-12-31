import { listenFor, phone } from '../phone/phone';

/** The page's line to the skills. It is opened with the first skill and is separate from Kronos's and Apollo's. */
export type SkillEvent = { say?: string; result?: unknown };
type Waiting = { done: (result: unknown) => void; failed: (error: Error) => void; event?: (event: SkillEvent) => void };
type Pipe = Pick<WebSocket, 'close'> & { send(text: string): void };
type Answer = { id: number; ok?: boolean; result?: unknown; error?: string; event?: SkillEvent };

export class SkillLine {
  private socket: Pipe | null = null;
  private opening: Promise<Pipe> | null = null;
  private readonly waiting = new Map<number, Waiting>();
  private next = 1;

  constructor(private readonly skill: string) {}

  private connect() {
    return (this.opening ??= phone ? this.inApp() : new Promise<Pipe>((done, failed) => {
      const socket = new WebSocket(`ws://${location.host}/skills`);
      socket.onopen = () => done((this.socket = socket));
      socket.onmessage = ({ data }) => this.take(JSON.parse(data));
      socket.onclose = () => {
        this.socket = this.opening = null;
        const lost = new Error('Kronos is not answering. Is he still running?');
        failed(lost);
        for (const one of this.waiting.values()) one.failed(lost);
        this.waiting.clear();
      };
    }));
  }

  private take(m: Answer) {
    const one = this.waiting.get(m.id);
    if (!one) return;
    if (m.event) return one.event?.(m.event);
    this.waiting.delete(m.id);
    if (m.ok) one.done(m.result);
    else one.failed(new Error(m.error));
  }

  /** In the Android app the messages travel with the page's others. */
  private async inApp(): Promise<Pipe> {
    listenFor<Answer>('skills', (m) => this.take(m));
    return (this.socket = {
      send: (text) => phone!.post(`{"skills":${text}}`),
      close: () => {
        listenFor('skills', undefined);
        phone!.post('{"skills":null}');
        this.socket = this.opening = null;
      },
    });
  }

  /** Asks the skill for something. `stop` gives it up. */
  ask<T>(what: string, args: object = {}, event?: (event: SkillEvent) => void) {
    const id = this.next++;
    const answer = (async () => {
      const fresh = !this.socket;
      const socket = await this.connect();
      // After a lost connection the skill has to be opened again.
      if (fresh && what !== 'open') await this.send(socket, this.next++, 'open', {});
      return this.send<T>(socket, id, what, args, event);
    })();
    return { answer, stop: () => void this.socket?.send(JSON.stringify({ id: this.next++, do: 'cancel', of: id })) };
  }

  private send<T>(socket: Pipe, id: number, what: string, args: object, event?: (event: SkillEvent) => void) {
    return new Promise<T>((done, failed) => {
      this.waiting.set(id, { done: done as (result: unknown) => void, failed, event });
      socket.send(JSON.stringify({ id, skill: this.skill, do: what, args }));
    });
  }

  close() {
    this.socket?.close();
  }
}
