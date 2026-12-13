import { createHash } from 'crypto';
import { copyFileSync, createReadStream, createWriteStream, existsSync, mkdirSync, readFileSync, renameSync, rmSync, statSync, writeFileSync } from 'fs';
import { dirname, join } from 'path';

import type { PlaceConfig } from './config';
import { pool } from './db';

export interface StoredObject { bucket: string; key: string; size: number; sha256: string; contentType: string }

/**
 * Files the runner keeps, as objects: bucket + key. The `fs` driver keeps a bucket as a folder on this
 * machine; the `s3` driver speaks the S3 API (RustFS locally, or any S3) through @constructive-io/s3-utils,
 * so moving to an object server is a change to watch-flow.json, not to code. The models read files, so
 * `localPath` hands back the object itself (fs) or a cached copy (s3).
 */
export interface ObjectStore {
  driver: 'fs' | 's3';
  bucket: string;
  put(key: string, source: Buffer | { file: string; move?: boolean }, contentType?: string): Promise<StoredObject>;
  localPath(key: string): Promise<string>;
  exists(key: string): Promise<boolean>;
  remove(key: string): Promise<void>;
}

const typeOf = (key: string) => (/\.png$/i.test(key) ? 'image/png' : /\.mp4$/i.test(key) ? 'video/mp4' : /\.json$/i.test(key) ? 'application/json' : /\.(md|txt)$/i.test(key) ? 'text/plain' : 'image/jpeg');
const sha256 = (data: Buffer) => createHash('sha256').update(data).digest('hex');

class FsStore implements ObjectStore {
  driver = 'fs' as const;
  constructor(public bucket: string, private root: string) {}
  private path(key: string) { return join(this.root, this.bucket, key); }
  async put(key: string, source: Buffer | { file: string; move?: boolean }, contentType = typeOf(key)): Promise<StoredObject> {
    const target = this.path(key);
    mkdirSync(dirname(target), { recursive: true });
    if (Buffer.isBuffer(source)) writeFileSync(target, source);
    else if (source.move) renameSync(source.file, target);
    else copyFileSync(source.file, target);
    const data = readFileSync(target);
    return { bucket: this.bucket, key, size: data.length, sha256: sha256(data), contentType };
  }
  async localPath(key: string) { return this.path(key); }
  async exists(key: string) { return existsSync(this.path(key)); }
  async remove(key: string) { rmSync(this.path(key), { force: true }); }
}

class S3Store implements ObjectStore {
  driver = 's3' as const;
  private client: any;
  private s3: any;
  constructor(public bucket: string, private cache: string, private cfg: NonNullable<PlaceConfig['storage']['s3']>) {}
  private open() {
    if (!this.client) {
      // Loaded only when an S3 store is configured.
      this.s3 = require('@constructive-io/s3-utils');
      const accessKeyId = process.env[this.cfg.access_key_env];
      const secretAccessKey = process.env[this.cfg.secret_key_env];
      if (!accessKeyId || !secretAccessKey) throw new Error(`set ${this.cfg.access_key_env} and ${this.cfg.secret_key_env} for the object store (eval "$(pgpm env --rustfs)")`);
      this.client = this.s3.createS3Client({ provider: this.cfg.provider, endpoint: this.cfg.endpoint, region: this.cfg.region, accessKeyId, secretAccessKey });
    }
    return this.client;
  }
  async put(key: string, source: Buffer | { file: string; move?: boolean }, contentType = typeOf(key)): Promise<StoredObject> {
    const client = this.open();
    const data = Buffer.isBuffer(source) ? source : readFileSync(source.file);
    const { Readable } = require('stream');
    await this.s3.upload({ client, bucket: this.bucket, key, contentType, readStream: Readable.from(data) });
    if (!Buffer.isBuffer(source) && source.move) rmSync(source.file, { force: true });
    return { bucket: this.bucket, key, size: data.length, sha256: sha256(data), contentType };
  }
  async localPath(key: string) {
    const target = join(this.cache, this.bucket, key);
    if (!existsSync(target) || statSync(target).size === 0) {
      mkdirSync(dirname(target), { recursive: true });
      await this.s3.download({ client: this.open(), bucket: this.bucket, key, writeStream: createWriteStream(target) });
    }
    return target;
  }
  async exists(key: string) { return this.s3.fileExists({ client: this.open(), bucket: this.bucket, key }); }
  async remove(key: string) {
    const { DeleteObjectCommand } = require('@aws-sdk/client-s3');
    await this.open().send(new DeleteObjectCommand({ Bucket: this.bucket, Key: key }));
    rmSync(join(this.cache, this.bucket, key), { force: true });
  }
}

export function openStore(place: PlaceConfig): ObjectStore {
  const s = place.storage;
  if (s.driver === 's3') {
    if (!s.s3) throw new Error('storage.driver is s3 but storage.s3 is not configured');
    return new S3Store(s.bucket, s.root, s.s3);
  }
  return new FsStore(s.bucket, s.root);
}

/** Put an object on record in media_watch.objects (the database is the source of truth). */
export async function record(place: PlaceConfig, obj: StoredObject, item: string | null, role: 'still' | 'clip' | 'incident', seenAt?: number): Promise<void> {
  await pool(place.database).query(
    `INSERT INTO media_watch.objects (bucket, key, item, role, size, sha256, content_type, seen_at)
     VALUES ($1, $2, $3, $4, $5, $6, $7, to_timestamp($8))
     ON CONFLICT (bucket, key) DO UPDATE SET size = EXCLUDED.size, sha256 = EXCLUDED.sha256, deleted_at = NULL`,
    [obj.bucket, obj.key, item, role, obj.size, obj.sha256, obj.contentType, seenAt ?? null]);
}

export { createReadStream };
