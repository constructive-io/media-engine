import type { PlaceConfig } from './config';
import { pool } from './db';

export interface RetainReport { items: number; objects: number; bytes: number; evicted: number; pruned: { bucket: string; removed: number; bytes: number }[] }

/**
 * Time-based retention for what the runner knows about: stills of discarded items go after `discarded_days`; stills and
 * clips of escalated items after `escalated_days`. Incident packages, sidecars, decisions, sightings and fingerprints are
 * kept. Then the store applies its own bucket policies (data older than a bucket's days, caches over their size cap,
 * least lately used first), and objects the store removed on its own are marked gone in media_watch.objects.
 */
export async function retain(place: PlaceConfig, dryRun = false): Promise<RetainReport> {
  const db = pool(place.database);
  const { rows } = await db.query(
    `SELECT o.bucket, o.key, o.size, i.key AS item FROM media_watch.objects o JOIN media_watch.inbox i ON i.key = o.item
      WHERE o.deleted_at IS NULL AND o.role IN ('still', 'clip')
        AND ((i.status = 'discarded' AND i.decided_at < now() - make_interval(days => $1))
          OR (i.status IN ('escalated', 'reported', 'failed') AND i.decided_at < now() - make_interval(days => $2)))`,
    [place.retention.discarded_days, place.retention.escalated_days]);
  const items = new Set<string>();
  let bytes = 0;
  for (const r of rows) {
    items.add(r.item);
    bytes += Number(r.size);
    if (dryRun) continue;
    await place.store.bucket(r.bucket).remove(r.key);
    await db.query('UPDATE media_watch.objects SET deleted_at = now() WHERE bucket = $1 AND key = $2', [r.bucket, r.key]);
  }
  if (!dryRun && items.size) await db.query('UPDATE media_watch.inbox SET images_removed_at = now() WHERE key = ANY($1)', [[...items]]);

  const pruned = (await place.store.prune({ dryRun })).filter(p => p.removed > 0).map(p => ({ bucket: p.bucket, removed: p.removed, bytes: p.bytes }));
  let evicted = 0;
  if (!dryRun) {
    const { rows: kept } = await db.query('SELECT bucket, key FROM media_watch.objects WHERE deleted_at IS NULL');
    for (const o of kept) {
      if (!place.store.config.buckets[o.bucket]) continue;
      if (!(await place.store.bucket(o.bucket).exists(o.key))) {
        await db.query('UPDATE media_watch.objects SET deleted_at = now() WHERE bucket = $1 AND key = $2', [o.bucket, o.key]);
        evicted++;
      }
    }
  }
  return { items: items.size, objects: rows.length, bytes, evicted, pruned };
}
