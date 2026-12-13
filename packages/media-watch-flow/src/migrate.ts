import { createHash } from 'crypto';
import { existsSync, mkdirSync, readdirSync, readFileSync, renameSync, rmdirSync } from 'fs';
import { dirname, join } from 'path';

import type { PlaceConfig } from './config';
import { pool } from './db';
import { bucketOf } from './store';

const sha256 = (data: Buffer) => createHash('sha256').update(data).digest('hex');

function removeEmptyDirs(dir: string): void {
  if (!existsSync(dir)) return;
  for (const e of readdirSync(dir, { withFileTypes: true })) if (e.isDirectory()) removeEmptyDirs(join(dir, e.name));
  if (readdirSync(dir).length === 0) rmdirSync(dir);
}

/**
 * Move what the runner kept before storage lived in the store into the store's buckets, losing nothing:
 *  - every object in media_watch.objects of the legacy bucket is moved to its new bucket (by key prefix), its SHA-256 checked
 *    against the database, and its row updated;
 *  - the engine's stills folder becomes the `frames` bucket in one rename, with the paths in media.assets rewritten in the
 *    same transaction (undone if the rename fails).
 * Anything not in the database (clips the engine pulled on its own, say) is left where it is and reported. Safe to run again.
 */
export async function migrateLegacy(place: PlaceConfig, dryRun = false): Promise<string[]> {
  const legacy = place.legacy;
  if (!legacy) return ['nothing to migrate: this place names no legacy data folder (legacy_data in watch-flow.json)'];
  const out: string[] = [];
  const db = pool(place.database);
  const objectsRoot = join(legacy.data, 'objects', legacy.bucket);

  const { rows } = await db.query('SELECT bucket, key, size, sha256 FROM media_watch.objects WHERE bucket = $1 ORDER BY key', [legacy.bucket]);
  let moved = 0, already = 0, missing = 0, bytes = 0;
  for (const r of rows) {
    const target = bucketOf(r.key);
    const source = join(objectsRoot, r.key);
    const bucket = place.store.bucket(target);
    if (!existsSync(source)) {
      // Already moved by an earlier, interrupted run: the row still names the old bucket but the file is in place.
      if (await bucket.exists(r.key) && sha256(readFileSync(await bucket.localPath(r.key))) === r.sha256) {
        if (!dryRun) await db.query('UPDATE media_watch.objects SET bucket = $3 WHERE bucket = $1 AND key = $2', [legacy.bucket, r.key, target]);
        already++;
      } else {
        out.push(`  missing: ${r.key} (the database has it, the old folder does not)`);
        missing++;
      }
      continue;
    }
    const data = readFileSync(source);
    if (sha256(data) !== r.sha256) { out.push(`  skipped ${r.key}: its SHA-256 does not match the database`); missing++; continue; }
    if (dryRun) { moved++; bytes += data.length; continue; }
    const put = await bucket.put(r.key, { file: source, move: true });
    if (put.sha256 !== r.sha256) throw new Error(`${r.key} changed on the way (SHA-256 ${put.sha256} is not ${r.sha256}); the old copy is gone from ${source}, check ${await bucket.localPath(r.key)}`);
    await db.query('UPDATE media_watch.objects SET bucket = $3 WHERE bucket = $1 AND key = $2', [legacy.bucket, r.key, target]);
    moved++; bytes += data.length;
  }
  out.push(`objects: ${dryRun ? 'would move' : 'moved'} ${moved} (${(bytes / 1e6).toFixed(1)} MB), ${already} already in place, ${missing} not moved`);
  if (!dryRun) removeEmptyDirs(join(legacy.data, 'objects'));

  const oldStills = join(legacy.data, 'stills');
  const frames = place.store.dir('frames');
  if (existsSync(oldStills)) {
    if (readdirSync(frames).length) {
      out.push(`stills: ${oldStills} left in place, because ${frames} already has files (merge them by hand)`);
    } else {
      const { rows: n } = await db.query('SELECT count(*)::int AS n FROM media.assets WHERE left(path, length($1)) = $1', [oldStills + '/']);
      out.push(`stills: ${dryRun ? 'would move' : 'moving'} ${oldStills} to ${frames} and rewrite ${n[0].n} asset paths`);
      if (!dryRun) {
        const client = await db.connect();
        try {
          await client.query('BEGIN');
          const upd = await client.query(
            `UPDATE media.assets SET path = $2 || substr(path, length($1) + 1) WHERE left(path, length($1)) = $1`, [oldStills + '/', frames + '/']);
          await client.query(
            `UPDATE media.assets SET proxy_path = $2 || substr(proxy_path, length($1) + 1) WHERE proxy_path IS NOT NULL AND left(proxy_path, length($1)) = $1`, [oldStills + '/', frames + '/']);
          const other = await client.query('SELECT count(*)::int AS n FROM media_image.copies WHERE left(path, length($1)) = $1', [oldStills + '/']);
          if (other.rows[0].n) throw new Error(`media_image.copies still names ${other.rows[0].n} files under ${oldStills}; not moving`);
          mkdirSync(dirname(frames), { recursive: true });
          renameSync(oldStills, frames); // frames is an empty folder; rename replaces it
          await client.query('COMMIT');
          out.push(`stills: moved; ${upd.rowCount} asset paths rewritten`);
        } catch (error) {
          await client.query('ROLLBACK').catch((): void => undefined);
          out.push(`stills: not moved (${(error as Error).message})`);
        } finally { client.release(); }
      }
    }
  }
  return out;
}
