import { statfsSync, existsSync, rmSync, statSync } from 'fs';
import { join } from 'path';

import { prune as pruneCache, formatBytes } from 'appstash';

import { loadConfig, OpenOptions, saveConfig } from './config';
import { openDriver, walk } from './drivers';
import { assertBucketName, bucketDir } from './layout';
import type { BucketPolicy, ObjectDriver, ObjectStat, PutSource, StoreConfig, StoredObject } from './types';

const contentTypeOf = (key: string) =>
  /\.png$/i.test(key) ? 'image/png' : /\.mp4$/i.test(key) ? 'video/mp4' : /\.json$/i.test(key) ? 'application/json' : /\.(md|txt)$/i.test(key) ? 'text/plain' : 'image/jpeg';

export interface BucketInfo { bucket: string; policy: BucketPolicy; path: string; objects: number; bytes: number; oldest?: number; newest?: number }
export interface PruneResult { bucket: string; kind: 'cache' | 'data'; removed: number; bytes: number; dryRun: boolean; why: string }
export interface StoreInfo { app: string; driver: string; configFile: string; dirs: StoreConfig['dirs']; root: string; freeGb: number; minFreeGb: number; buckets: BucketInfo[]; bytes: number }

/** One named bucket: put, read back as a local file, list, remove. Reading a cache object counts as a use. */
export class Bucket {
  constructor(readonly name: string, private store: MediaStore) {}
  get policy(): BucketPolicy { return this.store.config.buckets[this.name]; }
  put(key: string, source: PutSource, contentType = contentTypeOf(key)): Promise<StoredObject> { return this.store.driver.put(this.name, key, source, contentType); }
  localPath(key: string): Promise<string> { return this.store.driver.localPath(this.name, key); }
  exists(key: string): Promise<boolean> { return this.store.driver.exists(this.name, key); }
  remove(key: string): Promise<void> { return this.store.driver.remove(this.name, key); }
  list(prefix?: string): Promise<ObjectStat[]> { return this.store.driver.list(this.name, prefix); }
  /** `store://bucket/key`: how a command line (the Python engine too) names this object once it is on this machine. */
  async ref(key: string): Promise<string> { await this.localPath(key); return `store://${this.name}/${key}`; }
  /** The folder a tool that wants a folder (the engine's `--into`) works in; made if missing. */
  dir(): string { return this.store.dir(this.name); }
}

export class MediaStore {
  readonly driver: ObjectDriver;
  private constructor(public config: StoreConfig) { this.driver = openDriver(config); }

  /** Open (and make) the app's appstash folders and read the saved config over `options.defaults`. */
  static open(app: string, options: OpenOptions = {}): MediaStore { return new MediaStore(loadConfig(app, options)); }

  get dirs(): StoreConfig['dirs'] { return this.config.dirs; }

  bucket(name: string): Bucket {
    if (!this.config.buckets[name]) throw new Error(`no bucket named "${name}" (have: ${this.bucketNames().join(', ')})`);
    return new Bucket(name, this);
  }
  bucketNames(): string[] { return Object.keys(this.config.buckets); }

  /** Add or change a bucket's policy (kept when the config is saved). */
  setBucket(name: string, policy: BucketPolicy): void { assertBucketName(name); this.config.buckets[name] = policy; }
  save(): string { return saveConfig(this.config); }

  /** The folder a bucket lives in on this machine (made if missing). */
  dir(bucket: string): string {
    const dir = bucketDir(this.config, bucket);
    require('fs').mkdirSync(dir, { recursive: true });
    return dir;
  }

  freeGb(): number {
    const s = statfsSync(this.config.dirs.data);
    return (Number(s.bavail) * Number(s.bsize)) / 1e9;
  }

  async info(): Promise<StoreInfo> {
    const buckets: BucketInfo[] = [];
    for (const name of this.bucketNames()) {
      const objects = await this.driver.list(name);
      const times = objects.map(o => o.modified);
      buckets.push({
        bucket: name, policy: this.config.buckets[name], path: bucketDir(this.config, name), objects: objects.length,
        bytes: objects.reduce((n, o) => n + o.size, 0), oldest: times.length ? Math.min(...times) : undefined, newest: times.length ? Math.max(...times) : undefined
      });
    }
    return {
      app: this.config.app, driver: this.config.driver, configFile: join(this.config.dirs.config, 'media-store.json'), dirs: this.config.dirs,
      root: this.config.root ?? join(this.config.dirs.data, 'buckets'), freeGb: this.freeGb(), minFreeGb: this.config.minFreeGb,
      buckets, bytes: buckets.reduce((n, b) => n + b.bytes, 0)
    };
  }

  /**
   * Apply every bucket's policy now. A cache is trimmed by appstash's prune (least lately used first, past its cap or ttl;
   * an entry used in the last ten minutes stays). A data bucket with `retainDays` loses files modified longer ago than that.
   */
  async prune(options: { bucket?: string; dryRun?: boolean; now?: number; recentMs?: number } = {}): Promise<PruneResult[]> {
    const now = options.now ?? Date.now();
    const results: PruneResult[] = [];
    const names = options.bucket ? [this.bucket(options.bucket).name] : this.bucketNames();
    for (const name of names) {
      const policy = this.config.buckets[name];
      if (policy.kind === 'cache') {
        if (this.config.driver !== 'fs') { results.push({ bucket: name, kind: 'cache', removed: 0, bytes: 0, dryRun: !!options.dryRun, why: 'cache caps apply to the fs driver only' }); continue; }
        const report = pruneCache({ cache: this.config.dirs.cache }, { kinds: { [name]: { capBytes: policy.capBytes, ttlMs: policy.ttlDays ? policy.ttlDays * 86_400_000 : undefined } }, dryRun: options.dryRun, now, recentMs: options.recentMs });
        const kind = report.kinds[0];
        results.push({ bucket: name, kind: 'cache', removed: kind?.going.length ?? 0, bytes: report.freed, dryRun: !!options.dryRun,
          why: `cap ${formatBytes(policy.capBytes)}, least lately used first${kind?.held ? `; ${kind.held}` : ''}` });
      } else {
        let removed = 0, bytes = 0;
        if (policy.retainDays) {
          const cutoff = now - policy.retainDays * 86_400_000;
          for (const o of await this.driver.list(name)) {
            if (o.modified >= cutoff) continue;
            removed++; bytes += o.size;
            if (!options.dryRun) await this.driver.remove(name, o.key);
          }
        }
        results.push({ bucket: name, kind: 'data', removed, bytes, dryRun: !!options.dryRun, why: policy.retainDays ? `older than ${policy.retainDays} days` : 'kept' });
      }
    }
    return results;
  }

  /** Empty every cache bucket (or one). Data buckets are never touched. Returns bytes freed. */
  async clearCache(bucket?: string): Promise<number> {
    let freed = 0;
    for (const name of bucket ? [bucket] : this.bucketNames()) {
      if (this.config.buckets[name]?.kind !== 'cache') { if (bucket) throw new Error(`"${name}" is a data bucket; the cache is only emptied of cache buckets`); continue; }
      const dir = bucketDir(this.config, name);
      if (!existsSync(dir)) continue;
      for (const f of walk(dir)) freed += statSync(f.path).size;
      rmSync(dir, { recursive: true, force: true });
    }
    return freed;
  }
}
