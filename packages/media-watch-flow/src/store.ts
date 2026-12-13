import type { StoredObject } from 'media-store';

import type { PlaceConfig } from './config';
import { pool } from './db';

/** Which bucket a key belongs in: the runner keeps its keys as `items/...`, `clips/...` and `incidents/...`. */
export function bucketOf(key: string): string {
  if (key.startsWith('clips/')) return 'clips';
  if (key.startsWith('incidents/')) return 'incidents';
  return 'inbox';
}

/** The runner's view of the store: one key space, routed to buckets by prefix. */
export interface WatchStore {
  put(key: string, source: Buffer | { file: string; move?: boolean }, contentType?: string): ReturnType<ReturnType<PlaceConfig['store']['bucket']>['put']>;
  localPath(key: string): Promise<string>;
  /** `store://bucket/key`, once the object is on this machine: how the engine is told where a file is. */
  ref(key: string): Promise<string>;
  exists(key: string): Promise<boolean>;
  remove(key: string): Promise<void>;
}

export function openStore(place: PlaceConfig): WatchStore {
  const b = (key: string) => place.store.bucket(bucketOf(key));
  return {
    put: (key, source, contentType) => b(key).put(key, source, contentType),
    localPath: key => b(key).localPath(key),
    ref: key => b(key).ref(key),
    exists: key => b(key).exists(key),
    remove: key => b(key).remove(key)
  };
}

/** Put an object on record in media_watch.objects (the database is the source of truth). */
export async function record(place: PlaceConfig, obj: StoredObject, item: string | null, role: 'still' | 'clip' | 'incident', seenAt?: number): Promise<void> {
  await pool(place.database).query(
    `INSERT INTO media_watch.objects (bucket, key, item, role, size, sha256, content_type, seen_at)
     VALUES ($1, $2, $3, $4, $5, $6, $7, to_timestamp($8))
     ON CONFLICT (bucket, key) DO UPDATE SET size = EXCLUDED.size, sha256 = EXCLUDED.sha256, deleted_at = NULL`,
    [obj.bucket, obj.key, item, role, obj.size, obj.sha256, obj.contentType, seenAt ?? null]);
}
