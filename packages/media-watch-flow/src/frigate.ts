import type { PlaceConfig } from './config';
import { run } from './exec';

export interface FrigateEvent {
  id: string;
  camera: string;
  label: string;
  start_time: number;
  end_time: number | null;
  has_snapshot?: boolean;
  data?: { box?: number[]; score?: number; top_score?: number; snapshot_frame_time?: number };
}

/** GET a path of the recorder's API, through the place's `via` command when it is on another machine. */
export async function get(place: PlaceConfig, path: string): Promise<Buffer> {
  const address = place.frigate.url.replace(/\/$/, '') + path;
  const via = place.frigate.via;
  // ssh hands its words to a shell on the other side, where ? and & mean something: quote the address.
  const quoted = via.length && via.some(v => v.endsWith('ssh')) ? `'${address}'` : address;
  const ran = await run(via.length ? [...via, quoted] : ['curl', '-s', '--max-time', '60', address], { binary: true, timeoutMs: 120_000 });
  if (ran.code !== 0) throw new Error(`the recorder did not answer for ${path.split('?')[0]}: ${ran.stderr.trim().slice(0, 300)}`);
  return ran.bytes ?? Buffer.alloc(0);
}

export async function events(place: PlaceConfig, after: number, label = 'person'): Promise<FrigateEvent[]> {
  const raw = await get(place, `/api/events?labels=${label}&after=${Math.floor(after)}&limit=${place.frigate.max_events * 5}`);
  const rows = JSON.parse(raw.toString('utf8') || '[]');
  if (!Array.isArray(rows)) throw new Error(`the recorder said: ${JSON.stringify(rows).slice(0, 200)}`);
  return rows as FrigateEvent[];
}

/** One full-size picture from the recording at a moment: a single frame (~130 KB), never a clip. */
export async function frame(place: PlaceConfig, recorderCamera: string, at: number): Promise<Buffer> {
  const data = await get(place, `/api/${recorderCamera}/recordings/${at.toFixed(3)}/snapshot.jpg`);
  if (data.length < 2 || data[0] !== 0xff || data[1] !== 0xd8) throw new Error(`no recorded picture of ${recorderCamera} at ${at.toFixed(3)} yet`);
  return data;
}

/** A padded clip of one camera: only ever for an escalation. */
export async function clip(place: PlaceConfig, recorderCamera: string, start: number, end: number): Promise<Buffer> {
  const data = await get(place, `/api/${recorderCamera}/start/${start.toFixed(3)}/end/${end.toFixed(3)}/clip.mp4`);
  if (data.length < 1024 || data[0] === 0x7b) throw new Error(`the recorder had no clip of ${recorderCamera} from ${start} to ${end}`);
  return data;
}
