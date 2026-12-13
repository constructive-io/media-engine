import { join } from 'path';

import type { BucketPolicy, StoreConfig } from './types';

/**
 * Where an object lives on disk. The Python engine implements the same rules (constructive_media/store.py):
 *  - cache bucket:  <dirs.cache>/<bucket>/<flat key>   (one file per object, so each is its own LRU entry)
 *  - data bucket:   <root or dirs.data/buckets>/<bucket>/<key>
 *  - s3 driver:     <dirs.cache>/_s3/<bucket>/<key>     (the local copy of a remote object)
 * A flat key keeps A-Z a-z 0-9 . _ - and writes every other byte of the UTF-8 key as %XX.
 */
export function flatKey(key: string): string {
  let out = '';
  for (const byte of Buffer.from(key, 'utf8')) {
    const c = String.fromCharCode(byte);
    out += /[A-Za-z0-9._-]/.test(c) ? c : '%' + byte.toString(16).toUpperCase().padStart(2, '0');
  }
  return out;
}

export const BUCKET_NAME = /^[a-z0-9][a-z0-9-]*$/;

export function assertBucketName(name: string): void {
  if (!BUCKET_NAME.test(name) || name === 'spaces') throw new Error(`bucket name "${name}" must be lower-case letters, digits and dashes (and not "spaces")`);
}

export function assertKey(key: string): void {
  if (!key || key.startsWith('/') || key.split('/').some(part => part === '..')) throw new Error(`object key "${key}" must be relative and stay inside its bucket`);
}

export function bucketDir(config: StoreConfig, bucket: string): string {
  const policy: BucketPolicy | undefined = config.buckets[bucket];
  if (!policy) throw new Error(`no bucket named "${bucket}" (have: ${Object.keys(config.buckets).join(', ')})`);
  if (config.driver === 's3') return join(config.dirs.cache, '_s3', bucket);
  return policy.kind === 'cache' ? join(config.dirs.cache, bucket) : join(config.root ?? join(config.dirs.data, 'buckets'), bucket);
}

export function objectPath(config: StoreConfig, bucket: string, key: string): string {
  assertKey(key);
  const dir = bucketDir(config, bucket);
  return config.driver === 'fs' && config.buckets[bucket].kind === 'cache' ? join(dir, flatKey(key)) : join(dir, key);
}
