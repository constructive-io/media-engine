/** How a bucket is kept. */
export type BucketPolicy =
  /** Temporary or derived files. Every object is its own entry; past the cap the least lately used go (appstash prune). */
  | { kind: 'cache'; capBytes: number; ttlDays?: number }
  /** Kept files. Without `retainDays` nothing is removed; with it, files older than that go (by modified time). */
  | { kind: 'data'; retainDays?: number };

export interface S3Config {
  provider: 's3' | 'minio' | 'rustfs' | 'r2' | 'gcs' | 'spaces';
  endpoint?: string;
  region: string;
  /** Remote bucket name is `<prefix>-<bucket>`. Default: the app name. */
  prefix?: string;
  access_key_env: string;
  secret_key_env: string;
}

/** A named place things come from. `type` picks the ingester; the rest is that ingester's own settings. */
export interface SourceSpec { type: string; enabled?: boolean; [setting: string]: unknown }

export interface StoreDirs { config: string; cache: string; data: string }

/**
 * The one config both Node and Python read: `<appstash config>/media-store.json`. It records the
 * resolved folders, so a reader never has to repeat appstash's own folder logic.
 */
export interface StoreConfig {
  version: 1;
  app: string;
  dirs: StoreDirs;
  driver: 'fs' | 's3';
  /** Where data buckets live instead of `<dirs.data>/buckets` (an override; cache buckets always stay in `dirs.cache`). */
  root?: string;
  /** Stop taking in new files when the disk has less free than this. */
  minFreeGb: number;
  buckets: Record<string, BucketPolicy>;
  sources: Record<string, SourceSpec>;
  s3?: S3Config;
  /** Settings a consumer keeps beside the store's own, by consumer name. */
  extra?: Record<string, any>;
}

export interface StoredObject { bucket: string; key: string; size: number; sha256: string; contentType: string }
export interface ObjectStat { key: string; size: number; modified: number; accessed?: number }

/** Where an object's bytes come from: a buffer, or a file (copied, or moved when `move`). */
export type PutSource = Buffer | { file: string; move?: boolean };

export interface ObjectDriver {
  readonly name: 'fs' | 's3';
  put(bucket: string, key: string, source: PutSource, contentType: string): Promise<StoredObject>;
  /** A file on this machine holding the object (fetched into the cache first, for s3). */
  localPath(bucket: string, key: string): Promise<string>;
  exists(bucket: string, key: string): Promise<boolean>;
  remove(bucket: string, key: string): Promise<void>;
  list(bucket: string, prefix?: string): Promise<ObjectStat[]>;
}
