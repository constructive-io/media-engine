// Recording from a microphone as it is, and judging the take before it is kept.
//
// The browser's own help (echo cancelling, noise suppression, automatic gain) is turned off:
// a voice is cloned from what it hears, and those change the voice. Samples are taken raw from
// an AudioWorklet and written as a 16-bit WAV, one channel.

const WORKLET = `
class Taking extends AudioWorkletProcessor {
  process(inputs) {
    const input = inputs[0];
    if (input && input[0]) this.port.postMessage(input[0].slice(0));
    return true;
  }
}
registerProcessor('taking', Taking);
`;

export type Microphone = { id: string; label: string };

export async function microphones(): Promise<Microphone[]> {
  const devices = (await navigator.mediaDevices.enumerateDevices()).filter(
    (device) => device.kind === 'audioinput' && device.deviceId !== 'default' && device.deviceId !== 'communications',
  );
  // Two microphones of one make share a name: number them, so the one that hears you can be told apart.
  const seen = new Map<string, number>();
  return devices.map((device, index) => {
    const label = device.label || `Microphone ${index + 1}`;
    const count = (seen.get(label) ?? 0) + 1;
    seen.set(label, count);
    const twins = devices.filter((other) => (other.label || '') === device.label).length > 1;
    return { id: device.deviceId, label: twins ? `${label} (${count})` : label };
  });
}

/** Where a level in dB sits on a meter or a waveform: 0 at -60 dB and below, 1 at full scale. */
export function height(db: number): number {
  return Math.max(0, Math.min(1, (db + 60) / 60));
}

/** Below this, nothing is being heard: a microphone that is off, muted, or the wrong one. */
export const SILENT_DB = -50;

/** An open microphone: a level to show, and a take to start and stop. */
export class Mic {
  private context: AudioContext;
  private stream: MediaStream;
  private analyser: AnalyserNode;
  private node: AudioWorkletNode;
  private chunks: Float32Array[] = [];
  private taking = false;
  private buffer: Float32Array<ArrayBuffer>;

  private constructor(context: AudioContext, stream: MediaStream, analyser: AnalyserNode, node: AudioWorkletNode) {
    this.context = context;
    this.stream = stream;
    this.analyser = analyser;
    this.node = node;
    this.buffer = new Float32Array(analyser.fftSize);
    node.port.onmessage = (event: MessageEvent<Float32Array>) => {
      if (this.taking) this.chunks.push(event.data);
    };
  }

  static async open(deviceId?: string): Promise<Mic> {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        deviceId: deviceId ? { exact: deviceId } : undefined,
        channelCount: 1,
        echoCancellation: false,
        noiseSuppression: false,
        autoGainControl: false,
      },
    });
    let context: AudioContext | undefined;
    try {
      context = new AudioContext();
      const url = URL.createObjectURL(new Blob([WORKLET], { type: 'text/javascript' }));
      try {
        await context.audioWorklet.addModule(url);
      } finally {
        URL.revokeObjectURL(url);
      }
      const source = context.createMediaStreamSource(stream);
      const analyser = context.createAnalyser();
      analyser.fftSize = 2048;
      const node = new AudioWorkletNode(context, 'taking', { numberOfInputs: 1, numberOfOutputs: 0, channelCount: 1 });
      source.connect(analyser);
      source.connect(node);
      return new Mic(context, stream, analyser, node);
    } catch (error) {
      // Opened but never handed over: let the microphone go.
      stream.getTracks().forEach((track) => track.stop());
      void context?.close().catch(() => undefined);
      throw error;
    }
  }

  get rate(): number {
    return this.context.sampleRate;
  }

  get label(): string {
    return this.stream.getAudioTracks()[0]?.label ?? 'microphone';
  }

  /** How loud the room is now, in dB below full scale, and the loudest sample. */
  level(): { db: number; peak: number } {
    this.analyser.getFloatTimeDomainData(this.buffer);
    let sum = 0;
    let peak = 0;
    for (const sample of this.buffer) {
      sum += sample * sample;
      peak = Math.max(peak, Math.abs(sample));
    }
    return { db: toDb(Math.sqrt(sum / this.buffer.length)), peak };
  }

  start() {
    this.chunks = [];
    this.taking = true;
    void this.context.resume();
  }

  stop(): Float32Array {
    this.taking = false;
    const length = this.chunks.reduce((total, chunk) => total + chunk.length, 0);
    const samples = new Float32Array(length);
    let at = 0;
    for (const chunk of this.chunks) {
      samples.set(chunk, at);
      at += chunk.length;
    }
    this.chunks = [];
    return samples;
  }

  close() {
    this.taking = false;
    this.node.disconnect();
    this.stream.getTracks().forEach((track) => track.stop());
    void this.context.close();
  }
}

export function toDb(value: number): number {
  return value > 0 ? 20 * Math.log10(value) : -120;
}

export function wav(samples: Float32Array, rate: number): Blob {
  const data = new DataView(new ArrayBuffer(44 + samples.length * 2));
  const text = (at: number, value: string) => [...value].forEach((letter, i) => data.setUint8(at + i, letter.charCodeAt(0)));
  text(0, 'RIFF');
  data.setUint32(4, 36 + samples.length * 2, true);
  text(8, 'WAVE');
  text(12, 'fmt ');
  data.setUint32(16, 16, true);
  data.setUint16(20, 1, true); // PCM
  data.setUint16(22, 1, true); // one channel
  data.setUint32(24, rate, true);
  data.setUint32(28, rate * 2, true);
  data.setUint16(32, 2, true);
  data.setUint16(34, 16, true);
  text(36, 'data');
  data.setUint32(40, samples.length * 2, true);
  samples.forEach((sample, i) => {
    const held = Math.max(-1, Math.min(1, sample));
    data.setInt16(44 + i * 2, held < 0 ? held * 0x8000 : held * 0x7fff, true);
  });
  return new Blob([data], { type: 'audio/wav' });
}

export async function decode(blob: Blob): Promise<{ samples: Float32Array; rate: number }> {
  const context = new OfflineAudioContext(1, 1, 48000);
  const sound = await context.decodeAudioData(await blob.arrayBuffer());
  return { samples: sound.getChannelData(0).slice(0), rate: sound.sampleRate };
}

export type Verdict = 'good' | 'fair' | 'poor';
export type Check = { id: string; title: string; verdict: Verdict; said: string };
export type Measured = {
  seconds: number;
  speechSeconds: number;
  before: number;
  after: number;
  floorDb: number;
  voiceDb: number;
  peakDb: number;
  /** The microphone heard nothing at all: nothing in it is worth keeping. */
  silent: boolean;
  checks: Check[];
};

const WINDOW = 0.05;

/** What a take is like, and whether it will make a good clip. */
export function measure(samples: Float32Array, rate: number): Measured {
  const size = Math.max(1, Math.round(rate * WINDOW));
  const levels: number[] = [];
  let peak = 0;
  for (let start = 0; start < samples.length; start += size) {
    let sum = 0;
    const end = Math.min(samples.length, start + size);
    for (let i = start; i < end; i++) {
      sum += samples[i] * samples[i];
      peak = Math.max(peak, Math.abs(samples[i]));
    }
    levels.push(toDb(Math.sqrt(sum / Math.max(1, end - start))));
  }
  const sorted = [...levels].sort((a, b) => a - b);
  const floorDb = sorted[Math.floor(sorted.length * 0.1)] ?? -120;
  const threshold = Math.max(floorDb + 14, -52);
  const talking = levels.map((level) => level > threshold);
  const first = talking.indexOf(true);
  const last = talking.lastIndexOf(true);
  const seconds = samples.length / rate;
  const speaking = first >= 0;
  const before = speaking ? first * WINDOW : seconds;
  const after = speaking ? seconds - (last + 1) * WINDOW : 0;
  const speechSeconds = speaking ? (last + 1 - first) * WINDOW : 0;
  const voiced = levels.filter((_, i) => talking[i]).sort((a, b) => a - b);
  const voiceDb = voiced.length ? voiced[Math.floor(voiced.length / 2)] : -120;
  const peakDb = toDb(peak);

  // Silent is about the microphone, not the speech: no moment of the take is loud enough to hear.
  const loudestDb = sorted[sorted.length - 1] ?? -120;
  const silent = loudestDb < SILENT_DB;
  const checks: Check[] = [];
  if (silent) {
    checks.push({
      id: 'heard',
      title: 'Nothing heard',
      verdict: 'poor',
      said: `The loudest moment is ${peakDb.toFixed(0)} dB, which is silence. The microphone is off, muted, or not the one you are speaking into: try the other one in the list.`,
    });
    return { seconds, speechSeconds: 0, before, after, floorDb, voiceDb, peakDb, silent, checks };
  }
  if (!speaking) {
    checks.push({
      id: 'room',
      title: 'Noisy room',
      verdict: 'poor',
      said: `Something was heard, up to ${loudestDb.toFixed(0)} dB, but no voice stands out from the room at ${floorDb.toFixed(0)} dB. The voice will copy the noise: find a quieter spot, or come closer.`,
    });
    return { seconds, speechSeconds: 0, before, after, floorDb, voiceDb, peakDb, silent, checks };
  }
  checks.push(
    speechSeconds >= 18
      ? { id: 'length', title: 'Long enough', verdict: 'good', said: `${speechSeconds.toFixed(0)} seconds of talk: the best 15 to 28 are cut from it.` }
      : speechSeconds >= 15
        ? { id: 'length', title: 'Just long enough', verdict: 'fair', said: `${speechSeconds.toFixed(0)} seconds of talk. A little more gives the cut room to choose.` }
        : { id: 'length', title: 'Too short', verdict: 'poor', said: `${speechSeconds.toFixed(0)} seconds of talk. A clip needs at least 15: read all the words.` },
  );
  checks.push(
    peakDb > -0.5
      ? { id: 'clipping', title: 'Too loud', verdict: 'poor', said: 'It hit the top of the scale and broke up. Turn the microphone down, or sit back a little.' }
      : voiceDb < -42
        ? { id: 'clipping', title: 'Very quiet', verdict: 'poor', said: `Your voice is at ${voiceDb.toFixed(0)} dB. Come closer, or turn the microphone up.` }
        : voiceDb < -32
          ? { id: 'clipping', title: 'A bit quiet', verdict: 'fair', said: `Your voice is at ${voiceDb.toFixed(0)} dB. It will do; a little closer is better.` }
          : { id: 'clipping', title: 'Good level', verdict: 'good', said: `Your voice is at ${voiceDb.toFixed(0)} dB, and it never hit the top.` },
  );
  const gap = voiceDb - floorDb;
  checks.push(
    floorDb < -58 || gap > 40
      ? { id: 'room', title: 'Quiet room', verdict: 'good', said: `The room is at ${floorDb.toFixed(0)} dB between words.` }
      : floorDb < -48 || gap > 28
        ? { id: 'room', title: 'Some room noise', verdict: 'fair', said: `The room is at ${floorDb.toFixed(0)} dB between words. The clip is cleaned if that helps; a quieter room is better.` }
        : { id: 'room', title: 'Noisy room', verdict: 'poor', said: `The room is at ${floorDb.toFixed(0)} dB between words, close to your voice. The voice will copy the noise: find a quieter spot.` },
  );
  checks.push(
    before >= 0.4 && after >= 0.6
      ? { id: 'ends', title: 'Quiet at both ends', verdict: 'good', said: 'There is a pause before the first word and after the last.' }
      : {
          id: 'ends',
          title: after < 0.6 ? 'Ends too soon' : 'Starts too soon',
          verdict: 'fair',
          said:
            after < 0.6
              ? 'Stay quiet for a second after the last word before stopping. A voice learns how lines end from its clip: one that stops sharp makes a voice that clips its endings.'
              : 'Wait a moment after starting before you speak.',
        },
  );
  return { seconds, speechSeconds, before, after, floorDb, voiceDb, peakDb, silent, checks };
}

/**
 * The take, drawn as a waveform of `width` columns: how loud each is, in dB.
 * Never scaled to the take's own loudest moment: a silent take has to look silent.
 */
export function outline(samples: Float32Array, width: number): number[] {
  const step = Math.max(1, Math.floor(samples.length / width));
  const shape: number[] = [];
  for (let column = 0; column < width; column++) {
    let sum = 0;
    let count = 0;
    for (let i = column * step; i < Math.min(samples.length, (column + 1) * step); i++) {
      sum += samples[i] * samples[i];
      count++;
    }
    shape.push(toDb(Math.sqrt(sum / Math.max(1, count))));
  }
  return shape;
}
