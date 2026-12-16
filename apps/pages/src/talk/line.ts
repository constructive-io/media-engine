// The conversation's socket, kept open: when it drops it is tried again, a little later each time.

import type { Told } from './types';

/** How long to wait before each try, in milliseconds; the last is waited every time after. */
const WAITS = [500, 1000, 2000, 4000, 8000];

export type LineEvents = {
  /** A conversation is open. `again` when one was open before: the engine remembers nothing of that one. */
  open(again: boolean): void;
  told(told: Told): void;
  sound(wav: ArrayBuffer): void;
  /** It is gone, and is tried again in this many milliseconds. */
  lost(retryIn: number): void;
};

export class Line {
  private socket: WebSocket | null = null;
  private timer: number | undefined;
  private tries = 0;
  private opened = false;
  private closed = false;

  constructor(private readonly events: LineEvents) {
    this.connect();
  }

  get open(): boolean {
    return this.socket?.readyState === WebSocket.OPEN;
  }

  /** Send a message, or a piece of the microphone's sound. Whether it went. */
  send(message: object | ArrayBuffer): boolean {
    if (!this.open) return false;
    this.socket!.send(message instanceof ArrayBuffer ? message : JSON.stringify(message));
    return true;
  }

  /** Try now, without waiting out the rest of the wait. */
  now(): void {
    if (this.closed || this.open || this.socket?.readyState === WebSocket.CONNECTING) return;
    window.clearTimeout(this.timer);
    this.connect();
  }

  /** Drop this conversation and open a new one: the engine starts with nothing remembered. */
  afresh(): void {
    window.clearTimeout(this.timer);
    this.release();
    this.opened = false;
    this.tries = 0;
    this.connect();
  }

  close(): void {
    this.closed = true;
    window.clearTimeout(this.timer);
    this.release();
  }

  private release(): void {
    const socket = this.socket;
    this.socket = null;
    if (!socket) return;
    socket.onopen = socket.onmessage = socket.onclose = socket.onerror = null;
    socket.close();
  }

  private connect(): void {
    const socket = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/talk`);
    socket.binaryType = 'arraybuffer';
    this.socket = socket;
    socket.onopen = () => {
      this.tries = 0;
      this.events.open(this.opened);
      this.opened = true;
    };
    socket.onmessage = (event: MessageEvent<string | ArrayBuffer>) => {
      if (typeof event.data !== 'string') return this.events.sound(event.data);
      try {
        const told = JSON.parse(event.data) as Told;
        if (told && typeof told === 'object' && typeof told.type === 'string') this.events.told(told);
      } catch {
        /* not a message of the conversation's */
      }
    };
    socket.onclose = () => {
      if (this.socket !== socket) return;
      this.socket = null;
      const wait = WAITS[Math.min(this.tries, WAITS.length - 1)];
      this.tries += 1;
      this.events.lost(wait);
      this.timer = window.setTimeout(() => this.connect(), wait);
    };
  }
}
