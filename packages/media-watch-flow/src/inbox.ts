import { existsSync, readdirSync, readFileSync, rmSync, statSync } from 'fs';
import { basename, extname, join } from 'path';

import type { PlaceConfig } from './config';
import { recorderName, slugOf } from './config';
import { pool } from './db';
import * as frigate from './frigate';
import type { Ticket, TicketSink } from 'media-store';

import { openStore, record } from './store';
import { local, unixOf } from './time';

export type Status = 'new' | 'discarded' | 'queued' | 'escalated' | 'reported' | 'failed';

/** One still of an item: the object it is kept as, and the moment it shows. */
export interface Still { key: string; at: number; file?: string }

/** What arrives with an item. In a sidecar file only camera and at are required. */
export interface Sidecar {
  key: string;
  camera: string;
  at: number;
  at_local?: string;
  source: string;
  event_id?: string;
  recorder_camera?: string;
  label?: string;
  score?: number;
  box?: number[];
  start?: number;
  end?: number;
  stills: Still[];
  [key: string]: any;
}

export interface Item extends Sidecar { probe?: any; status?: Status; decision?: string; reason?: string }

const IMAGE = /\.(jpe?g|png)$/i;
const safe = (s: string) => s.replace(/[^A-Za-z0-9._-]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 80);
/** A camera has one still per moment: nudge stills that share one a millisecond apart. */
function distinct<T extends { at: number }>(stills: T[]): T[] {
  const seen = new Set<string>();
  return stills.map(s => {
    let t = s.at;
    while (seen.has(t.toFixed(3))) t += 0.001;
    seen.add(t.toFixed(3));
    return { ...s, at: Number(t.toFixed(3)) };
  });
}

async function insert(place: PlaceConfig, s: Sidecar, kind = 'security'): Promise<boolean> {
  const { rowCount } = await pool(place.database).query(
    `INSERT INTO media_watch.inbox (key, camera, seen_at, source, kind, event_id, sidecar)
     VALUES ($1, $2, to_timestamp($3), $4, $5, $6, $7) ON CONFLICT DO NOTHING`,
    [s.key, s.camera, s.at, s.source, kind, s.event_id ?? null, s]);
  return rowCount > 0;
}

/**
 * Pictures dropped by hand into the drop folder (inbox/): name.jpg + name.json side by side, or a folder
 * with item.json and its pictures. Each becomes an item: the pictures become objects, the sidecar a row,
 * and the dropped files are moved out of the folder.
 */
export async function ingestDrops(place: PlaceConfig): Promise<string[]> {
  const drop = place.drop;
  if (!existsSync(drop)) return [];
  const store = openStore(place);
  const made: string[] = [];
  const entries = readdirSync(drop);
  const groups: { sidecarFile: string; images: string[]; base: string }[] = [];
  for (const name of entries) {
    const full = join(drop, name);
    if (statSync(full).isDirectory()) {
      if (existsSync(join(full, 'item.json'))) groups.push({ sidecarFile: join(full, 'item.json'), images: readdirSync(full).filter(f => IMAGE.test(f)).sort().map(f => join(full, f)), base: name });
    } else if (extname(name) === '.json') {
      const stem = name.slice(0, -5);
      const images = entries.filter(f => IMAGE.test(f) && f.slice(0, -extname(f).length) === stem).map(f => join(drop, f));
      if (images.length) groups.push({ sidecarFile: full, images, base: stem });
    }
  }
  for (const g of groups) {
    try {
      const raw = JSON.parse(readFileSync(g.sidecarFile, 'utf8'));
      if (!raw.camera) throw new Error('the sidecar names no camera');
      const camera = slugOf(place, raw.camera) ?? raw.camera;
      const at = unixOf(raw.at ?? raw.time ?? raw.start);
      const key = safe(raw.key ?? `drop-${g.base}-${Math.round(at)}`);
      const given = new Map<string, number>((raw.stills ?? []).map((s: any) => (typeof s === 'string' ? [s, at] : [s.file, unixOf(s.at ?? at)])));
      const stills: Still[] = [];
      for (const s of distinct(g.images.map(file => ({ file, at: given.get(basename(file)) ?? at })))) {
        const obj = await store.put(`items/${key}/${basename(s.file)}`, { file: s.file, move: false });
        stills.push({ key: obj.key, at: s.at, file: basename(s.file) });
        await insert(place, { ...raw, key, camera, at, at_local: local(at, place.timezone), source: raw.source ?? 'files', stills: [] }).catch(() => false);
        await record(place, obj, key, 'still', s.at);
      }
      const sidecar: Sidecar = { ...raw, key, camera, at, at_local: local(at, place.timezone), source: raw.source ?? 'files', stills };
      await pool(place.database).query('UPDATE media_watch.inbox SET sidecar = $2 WHERE key = $1 AND status = $3', [key, sidecar, 'new']);
      // The drop folder is only a way in: once kept as objects, the dropped files go.
      for (const f of g.images) rmSync(f, { force: true });
      rmSync(g.sidecarFile, { force: true });
      if (basename(g.sidecarFile) === 'item.json') rmSync(join(drop, g.base), { recursive: true, force: true });
      made.push(key);
    } catch (error) {
      console.error(`  drop ${g.base} skipped: ${(error as Error).message}`);
    }
  }
  return made;
}

/** Items not yet decided, oldest first, from the database. */
export async function waiting(place: PlaceConfig, keys?: string[], kinds?: string[]): Promise<Item[]> {
  const { rows } = await pool(place.database).query(
    `SELECT key, sidecar, status FROM media_watch.inbox WHERE status = 'new' AND ($1::text[] IS NULL OR key = ANY($1)) AND ($2::text[] IS NULL OR kind = ANY($2)) ORDER BY seen_at`,
    [keys ?? null, kinds ?? null]);
  return rows.map(r => ({ ...r.sidecar, key: r.key, status: r.status }));
}

export async function item(place: PlaceConfig, key: string): Promise<Item | undefined> {
  const { rows } = await pool(place.database).query('SELECT key, sidecar, status, decision, reason, probe FROM media_watch.inbox WHERE key = $1', [key]);
  return rows[0] && { ...rows[0].sidecar, key: rows[0].key, status: rows[0].status, decision: rows[0].decision, reason: rows[0].reason, probe: rows[0].probe };
}

/**
 * The Frigate source: the recorder's new, finished person events since the cursor, each kept as a few single
 * full-size frames from the recording (objects in the inbox bucket) and a ticket. Never a clip.
 */
export async function produce(place: PlaceConfig, now = Date.now() / 1000, options: { sink?: TicketSink; kind?: string; source?: string } = {}): Promise<{ events: number; made: number; later: number; failed: string[] }> {
  const db = pool(place.database);
  const store = openStore(place);
  const kind = options.kind ?? 'security';
  const sink: TicketSink = options.sink ?? { create: async (t: Ticket) => insert(place, t.payload as Sidecar, t.kind) };
  const cursorRow = await db.query("SELECT extract(epoch FROM at)::float8 AS at FROM media_watch.cursors WHERE name = 'frigate'");
  const cursor: number = cursorRow.rows[0]?.at ?? now - place.frigate.first_lookback_s;
  const found = await frigate.events(place, Math.max(cursor - 60, now - place.frigate.lookback_s - 3600));
  const known = new Set((await db.query("SELECT event_id FROM media_watch.inbox WHERE source = 'frigate' AND event_id = ANY($1)", [found.map(e => e.id)])).rows.map(r => r.event_id));
  let holdBack = now - place.frigate.settle_s;
  let made = 0;
  let later = 0;
  const failed: string[] = [];
  const todo = found.filter(e => !known.has(e.id) && slugOf(place, e.camera)).sort((a, b) => a.start_time - b.start_time);
  for (const e of todo) {
    // Still going, too fresh for the recording to hold it yet, or over this run's budget: next run.
    if (e.end_time == null || e.end_time > now - place.frigate.settle_s || made >= place.frigate.max_events) {
      holdBack = Math.min(holdBack, e.start_time);
      later++;
      continue;
    }
    const slug = slugOf(place, e.camera)!;
    const key = `frigate-${safe(e.id)}`;
    const best = e.data?.snapshot_frame_time ?? (e.start_time + e.end_time) / 2;
    const moments = [best];
    const n = place.frigate.stills_per_event;
    for (let i = 1; moments.length < n && i <= n + 2 && e.end_time - e.start_time > 2; i++) {
      const t = e.start_time + ((e.end_time - e.start_time) * i) / (n + 1);
      if (moments.every(m => Math.abs(t - m) > 1)) moments.push(t);
    }
    const sidecar: Sidecar = {
      key, camera: slug, at: Number(best.toFixed(3)), at_local: local(best, place.timezone), source: 'frigate', event_id: e.id,
      recorder_camera: e.camera, label: e.label, score: e.data?.top_score ?? e.data?.score, box: e.data?.box,
      start: e.start_time, end: e.end_time, stills: []
    };
    const objects: { obj: Awaited<ReturnType<typeof store.put>>; at: number }[] = [];
    try {
      for (const t of distinct(moments.sort((a, b) => a - b).map(at => ({ at })))) {
        const data = await frigate.frame(place, recorderName(place, slug), t.at);
        const obj = await store.put(`items/${key}/${slug}-${t.at.toFixed(3)}.jpg`, data);
        sidecar.stills.push({ key: obj.key, at: t.at });
        objects.push({ obj, at: t.at });
      }
    } catch (error) {
      failed.push(`${e.id}: ${(error as Error).message}`);
      if (!objects.length) { holdBack = Math.min(holdBack, e.start_time); continue; }
    }
    // The ticket first (the objects refer to it), then the files on record.
    const ticket: Ticket = { key, source: options.source ?? 'frigate', kind, at: sidecar.at, camera: slug, eventId: e.id, payload: sidecar };
    if (await sink.create(ticket)) for (const o of objects) await record(place, o.obj, key, 'still', o.at);
    made++;
  }
  await db.query(
    `INSERT INTO media_watch.cursors (name, at) VALUES ('frigate', to_timestamp($1))
     ON CONFLICT (name) DO UPDATE SET at = GREATEST(media_watch.cursors.at, EXCLUDED.at), updated_at = now()`,
    [Math.max(cursor, holdBack)]);
  return { events: todo.length, made, later, failed };
}
