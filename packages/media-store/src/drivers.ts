import { createHash } from 'crypto';
import { copyFileSync, createWriteStream, existsSync, mkdirSync, readdirSync, readFileSync, renameSync, rmSync, statSync, utimesSync, writeFileSync } from 'fs';
import { dirname, join, relative } from 'path';

import { assertKey, bucketDir, objectPath } from './layout';
import type { ObjectDriver, ObjectStat, PutSource, StoreConfig, StoredObject } from './types';

const sha256 = (data: Buffer) => createHash('sha256').update(data).digest('hex');

/** Every file under a folder, as the keys they have (relative paths), oldest information first not needed. */
function walk(dir: string, base = dir, out: { path: string; rel: string }[] = []): { path: string; rel: string }[] {
  if (!existsSync(dir)) return out;
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) walk(full, base, out);
    else if (entry.isFile() && !entry.name.endsWith('.kept')) out.push({ path: full, rel: relative(base, full) });
  }
  return out;
}

/** Cache keys are stored flat, so a listing has to decode the file name back to the key. */
function unflat(name: string): string {
  return Buffer.from(name.replace(/%([0-9A-F]{2})/g, (_m, h) => String.fromCharCode(parseInt(h, 16))), 'latin1').toString('utf8');
}

export class FsDriver implements ObjectDriver {
  readonly name = 'fs' as const;
  constructor(private config: StoreConfig) {}
  private path(bucket: string, key: string) { return objectPath(this.config, bucket, key); }
  async put(bucket: string, key: string, source: PutSource, contentType: string): Promise<StoredObject> {
    const target = this.path(bucket, key);
    mkdirSync(dirname(target), { recursive: true });
    if (Buffer.isBuffer(source)) writeFileSync(target, source);
    else if (source.move) { try { renameSync(source.file, target); } catch { copyFileSync(source.file, target); rmSync(source.file, { force: true }); } }
    else copyFileSync(source.file, target);
    const data = readFileSync(target);
    return { bucket, key, size: data.length, sha256: sha256(data), contentType };
  }
  async localPath(bucket: string, key: string) {
    const path = this.path(bucket, key);
    // A read is a use: the least lately used go first when a cache is over its cap.
    if (this.config.buckets[bucket].kind === 'cache' && existsSync(path)) { const now = new Date(); utimesSync(path, now, now); }
    return path;
  }
  async exists(bucket: string, key: string) { return existsSync(this.path(bucket, key)); }
  async remove(bucket: string, key: string) { rmSync(this.path(bucket, key), { force: true }); }
  async list(bucket: string, prefix = ''): Promise<ObjectStat[]> {
    const dir = bucketDir(this.config, bucket);
    const cache = this.config.buckets[bucket].kind === 'cache';
    return walk(dir).map(f => {
      const s = statSync(f.path);
      return { key: cache ? unflat(f.rel) : f.rel.split('\\').join('/'), size: s.size, modified: s.mtimeMs, accessed: s.atimeMs };
    }).filter(o => o.key.startsWith(prefix));
  }
}

/** An S3 API (RustFS locally, or any S3) through @constructive-io/s3-utils. Not exercised by the tests here. */
export class S3Driver implements ObjectDriver {
  readonly name = 's3' as const;
  private client: any;
  private s3: any;
  constructor(private config: StoreConfig) {}
  private remote(bucket: string) { return `${this.config.s3.prefix ?? this.config.app}-${bucket}`; }
  private open() {
    if (!this.client) {
      this.s3 = require('@constructive-io/s3-utils');
      const accessKeyId = process.env[this.config.s3.access_key_env];
      const secretAccessKey = process.env[this.config.s3.secret_key_env];
      if (!accessKeyId || !secretAccessKey) throw new Error(`set ${this.config.s3.access_key_env} and ${this.config.s3.secret_key_env} for the object store (eval "$(pgpm env --rustfs)")`);
      this.client = this.s3.createS3Client({ provider: this.config.s3.provider, endpoint: this.config.s3.endpoint, region: this.config.s3.region, accessKeyId, secretAccessKey });
    }
    return this.client;
  }
  async put(bucket: string, key: string, source: PutSource, contentType: string): Promise<StoredObject> {
    assertKey(key);
    const data = Buffer.isBuffer(source) ? source : readFileSync(source.file);
    const { Readable } = require('stream');
    const client = this.open();
    await this.s3.upload({ client, bucket: this.remote(bucket), key, contentType, readStream: Readable.from(data) });
    if (!Buffer.isBuffer(source) && source.move) rmSync(source.file, { force: true });
    return { bucket, key, size: data.length, sha256: sha256(data), contentType };
  }
  async localPath(bucket: string, key: string) {
    const target = objectPath(this.config, bucket, key);
    if (!existsSync(target) || statSync(target).size === 0) {
      const client = this.open();
      mkdirSync(dirname(target), { recursive: true });
      await this.s3.download({ client, bucket: this.remote(bucket), key, writeStream: createWriteStream(target) });
    }
    return target;
  }
  async exists(bucket: string, key: string) { const client = this.open(); return this.s3.fileExists({ client, bucket: this.remote(bucket), key }); }
  async remove(bucket: string, key: string) {
    const { DeleteObjectCommand } = require('@aws-sdk/client-s3');
    await this.open().send(new DeleteObjectCommand({ Bucket: this.remote(bucket), Key: key }));
    rmSync(objectPath(this.config, bucket, key), { force: true });
  }
  async list(bucket: string, prefix = ''): Promise<ObjectStat[]> {
    const { ListObjectsV2Command } = require('@aws-sdk/client-s3');
    const out: ObjectStat[] = [];
    let token: string | undefined;
    do {
      const page: any = await this.open().send(new ListObjectsV2Command({ Bucket: this.remote(bucket), Prefix: prefix, ContinuationToken: token }));
      for (const o of page.Contents ?? []) out.push({ key: o.Key, size: o.Size ?? 0, modified: o.LastModified ? new Date(o.LastModified).getTime() : 0 });
      token = page.IsTruncated ? page.NextContinuationToken : undefined;
    } while (token);
    return out;
  }
}

export function openDriver(config: StoreConfig): ObjectDriver {
  return config.driver === 's3' ? new S3Driver(config) : new FsDriver(config);
}
export { walk };
