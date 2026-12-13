import { createHash } from 'crypto';
import { existsSync, readFileSync } from 'fs';
import { basename } from 'path';

import type { NodeDefinitionWithImpl } from '@fbp/evaluator';

import type { PlaceConfig } from './config';
import { recorderName } from './config';
import { pool } from './db';
import { media } from './exec';
import * as frigate from './frigate';
import type { Item } from './inbox';
import { openStore, record } from './store';
import { isoOf, local } from './time';

/** What every node of one graph run shares. */
export interface NodeContext {
  place: PlaceConfig;
  /** The graph's own executor (its meta.executor), used when a node names none. */
  graphExecutor?: string;
  log: (line: string) => void;
}

/** A graph run's result: what the graph decided, and anything it found on the way. */
export interface GraphResult {
  verdict: 'done' | 'escalate' | 'reported';
  next?: string;
  reason: string;
  facts?: any;
  [key: string]: any;
}

const EXECUTOR = { name: 'executor', type: 'string', default: '' } as const;

/** The trace's starting track for an item: its best person sighting, else the largest person near its moment. */
async function startTrack(place: PlaceConfig, item: Item): Promise<number | null> {
  const db = pool(place.database);
  const best = item.probe?.stills?.flatMap((s: any) => s.people ?? []).sort((a: any, b: any) => b.box[2] * b.box[3] - a.box[2] * a.box[3])[0];
  if (best?.sighting) {
    const { rows } = await db.query('SELECT track_no FROM media_watch.sightings WHERE id = $1', [best.sighting]);
    if (rows[0]?.track_no != null) return rows[0].track_no;
  }
  const { rows } = await db.query(
    `SELECT s.track_no FROM media_watch.sightings s JOIN media_watch.frames f ON f.asset_id = s.asset_id
       JOIN media_watch.cameras c ON c.id = f.camera_id
      WHERE c.slug = $1 AND s.kind = 'person' AND s.track_no IS NOT NULL
        AND f.seen_at BETWEEN to_timestamp($2) - interval '4 seconds' AND to_timestamp($2) + interval '4 seconds'
      ORDER BY abs(extract(epoch FROM f.seen_at) - $2), s.w * s.h DESC LIMIT 1`, [item.camera, item.at]);
  return rows[0]?.track_no ?? null;
}

const span = (item: Item) => ({ start: item.start ?? item.at, end: item.end ?? item.at });

/** The node library escalation graphs are drawn with (category `watch`). Each wraps an engine command or a query. */
export function watchDefinitions(ctx: NodeContext): NodeDefinitionWithImpl[] {
  const { place } = ctx;
  const run = (args: string[], props: Record<string, any>, env?: Record<string, string>) =>
    media(place, args, { executor: props.executor || undefined, graphExecutor: ctx.graphExecutor, env });
  return [
    {
      context: 'js', category: 'watch', name: 'neighbors', icon: 'share-2',
      description: 'The cameras someone could have walked to or from (by the topology), and the stretch of time to look in',
      inputs: [{ name: 'item', type: 'json' }],
      outputs: [{ name: 'cameras', type: 'json' }, { name: 'since', type: 'number' }, { name: 'until', type: 'number' }],
      props: [{ name: 'include_self', type: 'boolean', default: true }, { name: 'most_s', type: 'number', default: 0 }],
      impl: ({ item }, props) => {
        const links = place.topology.links.filter(l => l.cameras.includes(item.camera));
        const cameras = links.map(l => l.cameras.find(c => c !== item.camera)!).filter(c => !place.cameras.find(k => k.slug === c)?.disabled);
        const most = props.most_s || Math.max(60, ...links.map(l => l.most_s));
        const { start, end } = span(item);
        return { cameras: props.include_self ? [item.camera, ...cameras] : cameras, since: start - most, until: end + most };
      }
    },
    {
      context: 'js', category: 'watch', name: 'index', icon: 'download',
      description: 'Single full-size stills across the recorder\'s own person events on these cameras (media watch index); never a clip',
      inputs: [{ name: 'cameras', type: 'json' }, { name: 'since', type: 'number' }, { name: 'until', type: 'number' }],
      outputs: [{ name: 'ready', type: 'boolean' }, { name: 'stills', type: 'number' }],
      props: [{ name: 'every', type: 'number', default: 3 }, { name: 'most', type: 'number', default: 8 }, EXECUTOR],
      impl: async ({ cameras, since, until }, props) => {
        if (!cameras?.length) return { ready: true, stills: 0 };
        // Stills already on record for a camera and stretch (one every few seconds or better) are not fetched again.
        const { rows } = await pool(place.database).query(
          `SELECT c.slug, count(f.*)::int AS n FROM media_watch.cameras c LEFT JOIN media_watch.frames f ON f.camera_id = c.id
              AND f.seen_at BETWEEN to_timestamp($2) AND to_timestamp($3) WHERE c.slug = ANY($1) GROUP BY c.slug`, [cameras, since, until]);
        const enough = (until - since) / props.every / 2;
        const fetch = cameras.filter((c: string) => (rows.find(r => r.slug === c)?.n ?? 0) < enough);
        if (!fetch.length) { ctx.log(`    index: stills already on record for ${cameras.join(',')}`); return { ready: true, stills: 0 }; }
        const ran = await run(['watch', 'index', ...fetch.flatMap((c: string) => ['--camera', c]), '--since', isoOf(since), '--until', isoOf(until),
          '--into', `${place.data}/stills`, '--every', String(props.every), '--most', String(props.most)], props);
        const stills = Number(/(\d+) stills from/.exec(ran.stdout)?.[1] ?? 0);
        ctx.log(`    index ${fetch.join(',')}: ${stills} new stills (${ran.seconds.toFixed(1)} s)`);
        return { ready: true, stills };
      }
    },
    {
      context: 'js', category: 'watch', name: 'look', icon: 'eye',
      description: 'People, how each looks and faces in the stills not yet looked at, then followed into tracks (media watch look)',
      inputs: [{ name: 'ready', type: 'any' }, { name: 'cameras', type: 'json' }, { name: 'since', type: 'number' }, { name: 'until', type: 'number' }],
      outputs: [{ name: 'ready', type: 'boolean' }, { name: 'summary', type: 'string' }],
      props: [{ name: 'confidence', type: 'number', default: 0.4 }, { name: 'device', type: 'string', default: '' }, EXECUTOR],
      impl: async ({ cameras, since, until }, props) => {
        const ran = await run(['watch', 'look', ...(cameras ?? []).flatMap((c: string) => ['--camera', c]), '--since', isoOf(since), '--until', isoOf(until),
          '--no-plates', '--confidence', String(props.confidence)], props, props.device ? { CONSTRUCTIVE_MEDIA_DEVICE: props.device } : undefined);
        const summary = ran.stdout.trim().split('\n').pop() ?? '';
        ctx.log(`    look: ${summary} (${ran.seconds.toFixed(1)} s)`);
        return { ready: true, summary };
      }
    },
    {
      context: 'js', category: 'watch', name: 'trace', icon: 'route',
      description: 'The item\'s person followed across cameras, limited by the topology (media watch trace)',
      inputs: [{ name: 'item', type: 'json' }, { name: 'ready', type: 'any' }],
      outputs: [{ name: 'steps', type: 'json' }, { name: 'track', type: 'number' }],
      props: [{ name: 'within', type: 'number', default: 30 }, EXECUTOR],
      impl: async ({ item }, props) => {
        const track = await startTrack(place, item);
        if (track == null) { ctx.log('    trace: no track to start from'); return { steps: [], track: null }; }
        const ran = await run(['watch', 'trace', `track:${track}`, '--topology', place.topologyPath, '--within', String(props.within), '--json'], props);
        const steps = JSON.parse(ran.stdout || '[]');
        ctx.log(`    trace track:${track}: ${steps.length} steps on ${new Set(steps.map((s: any) => s.camera)).size} cameras`);
        return { steps, track };
      }
    },
    {
      context: 'js', category: 'watch', name: 'path', icon: 'map',
      description: 'A trace in short: how many steps, which cameras, whether it reached inside, first and last seen',
      inputs: [{ name: 'steps', type: 'json' }],
      outputs: [{ name: 'path', type: 'json' }],
      props: [{ name: 'inside', type: 'json', default: [] }],
      impl: ({ steps }, props) => {
        const cameras = [...new Set<string>((steps ?? []).map((s: any) => s.camera))];
        const inside = cameras.filter(c => (props.inside ?? []).includes(c));
        return { path: { steps: steps?.length ?? 0, cameras, cameraCount: cameras.length, inside: inside.length > 0, insideCameras: inside,
          first: steps?.[0]?.from, last: steps?.[steps.length - 1]?.to, trace: steps ?? [] } };
      }
    },
    {
      context: 'js', category: 'watch', name: 'clip', icon: 'film',
      description: 'A padded clip of the item\'s camera from the recorder, kept as an object (only ever on escalation)',
      inputs: [{ name: 'item', type: 'json' }],
      outputs: [{ name: 'clip', type: 'json' }],
      props: [{ name: 'pad_s', type: 'number', default: 10 }, { name: 'most_s', type: 'number', default: 120 }],
      impl: async ({ item }, props) => {
        const { start: s0, end: e0 } = span(item);
        const start = s0 - props.pad_s;
        const end = Math.min(e0 + props.pad_s, start + props.most_s);
        const data = await frigate.clip(place, recorderName(place, item.camera), start, end);
        const obj = await openStore(place).put(`clips/${item.key}/${item.camera}-${start.toFixed(0)}-${end.toFixed(0)}.mp4`, data);
        await record(place, obj, item.key, 'clip', start);
        ctx.log(`    clip ${item.camera} ${(end - start).toFixed(0)} s, ${(obj.size / 1e6).toFixed(1)} MB`);
        return { clip: { key: obj.key, camera: item.camera, start, end, size: obj.size } };
      }
    },
    {
      context: 'js', category: 'watch', name: 'sample', icon: 'layers',
      description: 'Stills from a clip at a higher rate, put on record (media watch add)',
      inputs: [{ name: 'clip', type: 'json' }],
      outputs: [{ name: 'ready', type: 'boolean' }, { name: 'stills', type: 'number' }, { name: 'since', type: 'number' }, { name: 'until', type: 'number' }, { name: 'cameras', type: 'json' }],
      props: [{ name: 'fps', type: 'number', default: 2 }, EXECUTOR],
      impl: async ({ clip }, props) => {
        const path = await openStore(place).localPath(clip.key);
        const ran = await run(['watch', 'add', path, '--camera', clip.camera, '--start', isoOf(clip.start), '--into', `${place.data}/stills`, '--fps', String(props.fps)], props);
        const stills = Number(/(\d+) stills/.exec(ran.stdout)?.[1] ?? 0);
        return { ready: true, stills, since: clip.start, until: clip.end + 1, cameras: [clip.camera] };
      }
    },
    {
      context: 'js', category: 'watch', name: 'faces', icon: 'scan-face',
      description: 'What the closer look found on the item\'s camera: clear faces, named or not, and how long the person stayed',
      inputs: [{ name: 'item', type: 'json' }, { name: 'ready', type: 'any' }, { name: 'since', type: 'number' }, { name: 'until', type: 'number' }],
      outputs: [{ name: 'facts', type: 'json' }],
      props: [{ name: 'clear_px', type: 'number', default: 0 }, { name: 'linger_s', type: 'number', default: 0 }],
      impl: async ({ item, since, until }, props) => {
        const db = pool(place.database);
        const clearPx = props.clear_px || place.triage.clear_face_px;
        const { rows: [f] } = await db.query(
          `SELECT count(*)::int AS faces, count(*) FILTER (WHERE x.clear AND x.w * fr.width >= $4)::int AS clear,
                  count(*) FILTER (WHERE x.clear AND x.w * fr.width >= $4 AND x.persona_id IS NULL AND x.suggested_id IS NULL)::int AS unknown_clear,
                  coalesce(array_agg(DISTINCT p.name) FILTER (WHERE p.name IS NOT NULL), '{}') AS named,
                  max(x.w * fr.width)::int AS largest
             FROM media_image.faces x JOIN media_watch.frames fr ON fr.asset_id = x.asset_id
             JOIN media_watch.cameras c ON c.id = fr.camera_id LEFT JOIN media.personas p ON p.id = x.persona_id
            WHERE c.slug = $1 AND x.embedding IS NOT NULL AND fr.seen_at BETWEEN to_timestamp($2) AND to_timestamp($3)`,
          [item.camera, since, until, clearPx]);
        const track = await startTrack(place, item);
        const { rows: [t] } = track == null ? { rows: [{}] } : await db.query(
          `SELECT extract(epoch FROM max(fr.seen_at) - min(fr.seen_at))::float8 AS seconds, count(DISTINCT fr.asset_id)::int AS stills
             FROM media_watch.sightings s JOIN media_watch.frames fr ON fr.asset_id = s.asset_id WHERE s.track_no = $1`, [track]);
        const facts = { faces: f.faces, clearFaces: f.clear, unknownClearFaces: f.unknown_clear, named: f.named, largestFacePx: f.largest ?? 0,
          track, trackSeconds: t?.seconds ?? null, trackStills: t?.stills ?? 0,
          worth: f.unknown_clear > 0 || (props.linger_s > 0 && (t?.seconds ?? 0) >= props.linger_s) };
        ctx.log(`    faces: ${f.faces} (${f.clear} clear, ${f.unknown_clear} unknown clear); track ${track ?? '-'} ${t?.seconds?.toFixed?.(0) ?? '-'} s`);
        return { facts };
      }
    },
    {
      context: 'js', category: 'watch', name: 'escalate', icon: 'arrow-up-right',
      description: 'End this graph and hand the item to a heavier one',
      inputs: [{ name: 'when', type: 'any' }, { name: 'facts', type: 'json', optional: true }],
      outputs: [{ name: 'result', type: 'json' }],
      props: [{ name: 'graph', type: 'string', default: 'incident' }, { name: 'reason', type: 'string', default: '' }],
      impl: ({ facts }, props) => ({ result: { verdict: 'escalate', next: props.graph, reason: props.reason || `escalated to ${props.graph}`, facts } })
    },
    {
      context: 'js', category: 'watch', name: 'done', icon: 'check',
      description: 'End this graph: nothing more to do',
      inputs: [{ name: 'when', type: 'any' }, { name: 'facts', type: 'json', optional: true }],
      outputs: [{ name: 'result', type: 'json' }],
      props: [{ name: 'reason', type: 'string', default: 'nothing more found' }],
      impl: ({ facts }, props) => ({ result: { verdict: 'done', reason: props.reason, facts } })
    },
    {
      context: 'js', category: 'watch', name: 'package', icon: 'package',
      description: 'An incident package as objects: the stills, the path across cameras with times, a summary, a manifest of SHA-256s and a short notification text. Sends nothing.',
      inputs: [{ name: 'item', type: 'json' }, { name: 'history', type: 'json', optional: true }],
      outputs: [{ name: 'result', type: 'json' }],
      props: [{ name: 'title', type: 'string', default: 'Security review' }],
      impl: async ({ item, history }, props) => {
        const store = openStore(place);
        const prefix = `incidents/${item.key}/`;
        const files: { key: string; sha256: string; size: number; what: string }[] = [];
        const keep = async (name: string, data: Buffer, what: string, seenAt?: number) => {
          const obj = await store.put(prefix + name, data);
          await record(place, obj, item.key, 'incident', seenAt);
          files.push({ key: obj.key, sha256: obj.sha256, size: obj.size, what });
        };
        for (const s of item.stills ?? []) {
          const path = await store.localPath(s.key);
          if (existsSync(path)) await keep(`stills/${basename(s.key)}`, readFileSync(path), `${item.camera} at ${local(s.at, place.timezone)}`, s.at);
        }
        const runs: any[] = history ?? [];
        const trace = runs.map(r => r.path?.trace ?? r.facts?.trace ?? r.facts?.path?.trace).find(t => t?.length) ?? [];
        for (const step of trace) {
          if (step.example && existsSync(step.example)) await keep(`path/${basename(step.example)}`, readFileSync(step.example), `${step.camera} track ${step.track}`);
        }
        const tz = place.timezone;
        const lines = trace.map((s: any) => `- ${local(Date.parse(s.from) / 1000, tz)} to ${local(Date.parse(s.to) / 1000, tz).split(' ')[1]}  ${s.camera} (track ${s.track}, likeness ${s.likeness})`);
        const reasons = runs.map(r => `- ${r.graph}: ${r.reason}`);
        const summary = [`# ${props.title}: ${item.camera}, ${item.at_local ?? local(item.at, tz)}`, '',
          `Why: ${item.reason ?? item.decision ?? 'escalated'}`, '', '## Escalations', ...(reasons.length ? reasons : ['- (none before this)']), '',
          '## Path across cameras', ...(lines.length ? lines : ['- not traced']), '',
          '## Files', ...files.map(f => `- ${f.key.slice(prefix.length)}: ${f.what}`), '',
          'Leads to check on the stills, not conclusions. Nothing was sent to anyone.'].join('\n');
        const notification = `${props.title}: person on the ${place.cameras.find(c => c.slug === item.camera)?.name ?? item.camera} camera at ${item.at_local ?? local(item.at, tz)}. ${item.reason ?? ''}${trace.length ? ` Seen on ${new Set(trace.map((s: any) => s.camera)).size} camera(s).` : ''} Package: ${place.storage.bucket}/${prefix}`;
        await keep('summary.md', Buffer.from(summary), 'summary');
        await keep('notification.txt', Buffer.from(notification + '\n'), 'notification text (not sent)');
        await keep('timeline.json', Buffer.from(JSON.stringify({ item: { key: item.key, camera: item.camera, at: item.at, at_local: item.at_local, reason: item.reason }, trace, runs }, null, 2)), 'timeline');
        const manifest = Buffer.from(JSON.stringify({ made: new Date().toISOString(), files }, null, 2));
        await keep('manifest.json', manifest, 'manifest');
        ctx.log(`    package: ${files.length} files at ${place.storage.bucket}/${prefix} (manifest sha256 ${createHash('sha256').update(manifest).digest('hex').slice(0, 12)})`);
        return { result: { verdict: 'reported', reason: 'incident package written', package: `${place.storage.bucket}/${prefix}`, notification, files: files.length } };
      }
    }
  ];
}
