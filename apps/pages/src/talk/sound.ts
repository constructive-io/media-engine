// The page's sound: the answer played a sentence after another, and the microphone sent to the engine.
//
// Both go through one AudioContext, made at the first press: a browser plays nothing before one. The
// microphone is sent as the engine listens to it (`microphone.js`, an audio worklet kept beside the page).

import type { MicSettings } from './types';

let context: AudioContext | null = null;

/** The page's one AudioContext, woken if the browser has put it to sleep. */
export function audio(): AudioContext {
  if (!context) context = new AudioContext();
  if (context.state === 'suspended') void context.resume().catch(() => undefined);
  return context;
}

/** How loud what an analyser hears is now: 0 at -60 dB and below, 1 at full scale. */
export function level(analyser: AnalyserNode, held: Float32Array<ArrayBuffer>): number {
  analyser.getFloatTimeDomainData(held);
  let sum = 0;
  for (const sample of held) sum += sample * sample;
  const rms = Math.sqrt(sum / held.length);
  const db = rms > 0 ? 20 * Math.log10(rms) : -120;
  return Math.max(0, Math.min(1, (db + 60) / 60));
}

/** The answer, a sentence at a time: each plays when the one before has ended. */
export class Player {
  private playing: { source: AudioBufferSourceNode; id: number } | null = null;
  private waiting: { buffer: AudioBuffer; id: number }[] = [];
  private decoded: Promise<void> = Promise.resolve();
  /** Which answer is being played; sound from one that was stopped is dropped. */
  private answer = 0;
  private analyser: AnalyserNode | null = null;
  private held = new Float32Array(1024);
  /** Whether answers are said aloud. When not, each sentence counts as said the moment it comes. */
  aloud = true;

  constructor(
    private readonly events: {
      /** A sentence has started to be heard. */
      started(id: number): void;
      /** A sentence has been heard to its end. */
      ended(id: number): void;
      /** Whether anything is being played, or waiting to be, has changed. */
      changed(): void;
    },
  ) {}

  /** Whether a sentence is being played, or waiting to be. */
  get sounding(): boolean {
    return this.playing !== null || this.waiting.length > 0;
  }

  /** How loud the answer is now, 0 to 1. */
  level(): number {
    return this.analyser && this.playing ? level(this.analyser, this.held) : 0;
  }

  /** Play a sentence's sound, a WAV file, after whatever is before it. */
  play(wav: ArrayBuffer, id: number): void {
    if (!this.aloud) {
      this.events.started(id);
      this.events.ended(id);
      return;
    }
    const mine = this.answer;
    // One after another, in the order they came, however long each takes to open.
    this.decoded = this.decoded
      .then(() => audio().decodeAudioData(wav))
      .then((buffer) => {
        if (mine !== this.answer) return;
        this.waiting.push({ buffer, id });
        this.next();
        this.events.changed();
      })
      .catch(() => {
        // A sound that cannot be opened is not waited for.
        if (mine === this.answer) this.events.ended(id);
      });
  }

  /** Stop what is playing and drop what was waiting. */
  quiet(): void {
    this.answer += 1;
    this.waiting = [];
    if (this.playing) {
      this.playing.source.onended = null;
      try {
        this.playing.source.stop();
      } catch {
        /* it had already ended */
      }
      this.playing = null;
    }
    this.events.changed();
  }

  private next(): void {
    if (this.playing || !this.waiting.length) return;
    const sound = audio();
    if (!this.analyser) {
      this.analyser = sound.createAnalyser();
      this.analyser.fftSize = 1024;
      this.analyser.connect(sound.destination);
    }
    const { buffer, id } = this.waiting.shift()!;
    const source = sound.createBufferSource();
    source.buffer = buffer;
    source.connect(this.analyser);
    source.onended = () => {
      this.playing = null;
      this.events.ended(id);
      this.next();
      this.events.changed();
    };
    this.playing = { source, id };
    source.start();
    this.events.started(id);
  }
}

export type Device = { id: string; label: string };

/** The microphones the browser will name. It names none until one has been opened. */
export async function microphones(): Promise<Device[]> {
  if (!navigator.mediaDevices?.enumerateDevices) return [];
  const found = (await navigator.mediaDevices.enumerateDevices()).filter(
    (device) => device.kind === 'audioinput' && device.label && device.deviceId !== 'default' && device.deviceId !== 'communications',
  );
  // Two microphones of one make share a name: number them, so they can be told apart.
  const seen = new Map<string, number>();
  return found.map((device) => {
    const count = (seen.get(device.label) ?? 0) + 1;
    seen.set(device.label, count);
    const twins = found.filter((other) => other.label === device.label).length > 1;
    return { id: device.deviceId, label: twins ? `${device.label} (${count})` : device.label };
  });
}

/** Why a microphone could not be opened, for somebody to read and do something about. */
export type Trouble = { kind: 'denied' | 'none' | 'busy' | 'insecure' | 'other'; title: string; text: string };

export function whyNot(error: unknown): Trouble {
  const name = error instanceof DOMException || error instanceof Error ? error.name : '';
  if (name === 'NotAllowedError' || name === 'SecurityError')
    return {
      kind: 'denied',
      title: 'The browser was not allowed to use the microphone',
      text: 'Allow the microphone for this page (the icon at the left of the address bar), and in the system’s privacy settings if the browser is not allowed there. Then try again. Until then, turns can be typed.',
    };
  if (name === 'NotFoundError' || name === 'OverconstrainedError')
    return { kind: 'none', title: 'No microphone was found', text: 'Plug one in or switch one on, then try again. Until then, turns can be typed.' };
  if (name === 'NotReadableError' || name === 'AbortError')
    return {
      kind: 'busy',
      title: 'The microphone could not be read',
      text: 'Something else may be holding it, or the system is not letting the browser have it. Close what is using it, then try again.',
    };
  if (name === 'Insecure')
    return {
      kind: 'insecure',
      title: 'A browser gives no microphone to a page at this address',
      text: `Open the page as http://localhost:${location.port} or http://127.0.0.1:${location.port}. Until then, turns can be typed.`,
    };
  return { kind: 'other', title: 'The microphone could not be opened', text: error instanceof Error && error.message ? error.message : String(error) };
}

/** An open microphone, sent on a piece at a time as the engine listens to it. */
export class Mic {
  private held = new Float32Array(1024);

  private constructor(
    private readonly stream: MediaStream,
    private readonly source: MediaStreamAudioSourceNode,
    private readonly analyser: AnalyserNode,
    private readonly node: AudioWorkletNode,
  ) {}

  /**
   * Open the microphone and hand each piece of its sound to `heard`. `gone` is called if it stops by itself:
   * unplugged, or taken away by the system.
   */
  static async open(settings: MicSettings, heard: (sound: ArrayBuffer) => void, gone: () => void): Promise<Mic> {
    if (!navigator.mediaDevices?.getUserMedia) {
      const error = new Error('no microphone at this address');
      error.name = 'Insecure';
      throw error;
    }
    const sound = audio();
    const ask = (device: string) =>
      navigator.mediaDevices.getUserMedia({
        // The browser takes the answer back out of what the microphone hears, so it does not answer itself.
        audio: { deviceId: device ? { exact: device } : undefined, channelCount: 1, echoCancellation: settings.echo, noiseSuppression: settings.noise, autoGainControl: settings.level },
      });
    let stream: MediaStream;
    try {
      stream = await ask(settings.device);
    } catch (error) {
      // The one chosen before has gone: whichever the system would choose is opened instead.
      if (!settings.device || !(error instanceof DOMException) || (error.name !== 'OverconstrainedError' && error.name !== 'NotFoundError')) throw error;
      stream = await ask('');
    }
    try {
      await sound.audioWorklet.addModule('./microphone.js');
      const source = sound.createMediaStreamSource(stream);
      const analyser = sound.createAnalyser();
      analyser.fftSize = 1024;
      const node = new AudioWorkletNode(sound, 'microphone', { numberOfInputs: 1, numberOfOutputs: 0, channelCount: 1 });
      node.port.onmessage = (event: MessageEvent<ArrayBuffer>) => heard(event.data);
      source.connect(analyser);
      source.connect(node);
      const mic = new Mic(stream, source, analyser, node);
      stream.getAudioTracks()[0]?.addEventListener('ended', gone);
      return mic;
    } catch (error) {
      // Opened but never handed over: let the microphone go.
      stream.getTracks().forEach((track) => track.stop());
      throw error;
    }
  }

  /** The name of the microphone that was opened. */
  get label(): string {
    return this.stream.getAudioTracks()[0]?.label ?? '';
  }

  /** Which microphone was opened, as the browser knows it. */
  get device(): string {
    return this.stream.getAudioTracks()[0]?.getSettings().deviceId ?? '';
  }

  /** How loud the room is now, 0 to 1. */
  level(): number {
    return level(this.analyser, this.held);
  }

  close(): void {
    this.node.port.onmessage = null;
    this.node.disconnect();
    this.source.disconnect();
    this.stream.getTracks().forEach((track) => track.stop());
  }
}
