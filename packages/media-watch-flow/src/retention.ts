import type { PlaceConfig } from './config';
import { pool } from './db';
import { openStore } from './store';

/**
 * Stills of discarded items go after `discarded_days`; stills and clips of escalated items after
 * `escalated_days`. Incident packages, sidecars, decisions, sightings and fingerprints are kept.
 */
export async function retain(place: PlaceConfig, dryRun = false): Promise<{ items: number; objects: number; bytes: number }> {
  const db = pool(place.database);
  const store = openStore(place);
  const { rows } = await db.query(
    `SELECT o.bucket, o.key, o.size, i.key AS item FROM media_watch.objects o JOIN media_watch.inbox i ON i.key = o.item
      WHERE o.deleted_at IS NULL AND o.role IN ('still', 'clip') AND o.bucket = $1
        AND ((i.status = 'discarded' AND i.decided_at < now() - make_interval(days => $2))
          OR (i.status IN ('escalated', 'reported', 'failed') AND i.decided_at < now() - make_interval(days => $3)))`,
    [store.bucket, place.retention.discarded_days, place.retention.escalated_days]);
  const items = new Set<string>();
  let bytes = 0;
  for (const r of rows) {
    items.add(r.item);
    bytes += Number(r.size);
    if (dryRun) continue;
    await store.remove(r.key);
    await db.query('UPDATE media_watch.objects SET deleted_at = now() WHERE bucket = $1 AND key = $2', [r.bucket, r.key]);
  }
  if (!dryRun && items.size) await db.query('UPDATE media_watch.inbox SET images_removed_at = now() WHERE key = ANY($1)', [[...items]]);
  return { items: items.size, objects: rows.length, bytes };
}
