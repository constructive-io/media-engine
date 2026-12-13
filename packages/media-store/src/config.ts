import { existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from 'fs';
import { dirname, join } from 'path';

import { appstash, AppStashOptions } from 'appstash';

import { assertBucketName } from './layout';
import type { BucketPolicy, StoreConfig } from './types';

export const CONFIG_FILE = 'media-store.json';
const GB = 1024 ** 3;

/** What a store has before anyone sets it up: kept inbox stills, kept incident packages, temporary clips and frames. */
export const DEFAULT_BUCKETS: Record<string, BucketPolicy> = {
  inbox: { kind: 'data', retainDays: 14 },
  incidents: { kind: 'data' },
  frames: { kind: 'data', retainDays: 7 },
  clips: { kind: 'cache', capBytes: 1 * GB }
};

export interface OpenOptions extends Pick<AppStashOptions, 'baseDir'> {
  /** Defaults a consumer ships (its own watch-flow.json, say): below the saved config, above the built-in ones. */
  defaults?: Partial<Omit<StoreConfig, 'dirs' | 'app' | 'version'>>;
}

export function configPath(config: Pick<StoreConfig, 'dirs'>): string {
  return join(config.dirs.config, CONFIG_FILE);
}

function isObject(v: unknown): v is Record<string, any> { return !!v && typeof v === 'object' && !Array.isArray(v); }

/** Deep merge for plain objects; arrays and scalars in `over` replace. Bucket policies are replaced whole, not merged. */
function merge<T>(base: T, over: any, whole: string[] = []): T {
  if (!isObject(base) || !isObject(over)) return (over === undefined ? base : over) as T;
  const out: Record<string, any> = { ...base };
  for (const [k, v] of Object.entries(over)) out[k] = whole.includes(k) || !isObject(out[k]) ? v : merge(out[k], v);
  return out as T;
}

/** Validate a config the way a reader should before using it. Throws a message that names the problem. */
export function validate(config: StoreConfig): StoreConfig {
  if (config.version !== 1) throw new Error(`media-store config version ${config.version} is not supported`);
  for (const [name, policy] of Object.entries(config.buckets)) {
    assertBucketName(name);
    if (policy.kind === 'cache' && !(policy.capBytes > 0)) throw new Error(`bucket "${name}" is a cache and needs capBytes > 0`);
    if (policy.kind !== 'cache' && policy.kind !== 'data') throw new Error(`bucket "${name}" has an unknown kind`);
  }
  if (config.driver !== 'fs' && config.driver !== 's3') throw new Error(`driver must be fs or s3, not ${config.driver}`);
  if (config.driver === 's3' && !config.s3) throw new Error('driver is s3 but there is no s3 block');
  return config;
}

/** The saved config (if any) over the consumer's defaults over the built-in ones, with appstash's folders made. */
export function loadConfig(app: string, options: OpenOptions = {}): StoreConfig {
  const dirs = appstash(app, { ensure: true, baseDir: options.baseDir });
  const base: StoreConfig = {
    version: 1, app, dirs: { config: dirs.config, cache: dirs.cache, data: dirs.data },
    driver: 'fs', minFreeGb: 5, buckets: structuredClone(DEFAULT_BUCKETS), sources: {}
  };
  const withDefaults = merge(base, options.defaults ?? {}, ['buckets']);
  const file = join(dirs.config, CONFIG_FILE);
  const saved = existsSync(file) ? JSON.parse(readFileSync(file, 'utf8')) : {};
  // The saved folders are where it was set up; this run's appstash folders win so a moved home still works.
  const { dirs: _ignored, app: _app, ...rest } = saved;
  const merged = structuredClone(merge(withDefaults, rest, ['buckets']));
  // A bucket added to the defaults later still shows up; a saved bucket's policy replaces the default one of that name.
  merged.buckets = structuredClone({ ...withDefaults.buckets, ...(rest.buckets ?? {}) });
  merged.dirs = base.dirs;
  merged.app = app;
  return validate(merged);
}

/** Write the config where Node and Python both read it (atomically, so no reader sees half a file). */
export function saveConfig(config: StoreConfig): string {
  validate(config);
  const file = configPath(config);
  mkdirSync(dirname(file), { recursive: true });
  const tmp = `${file}.${process.pid}.tmp`;
  writeFileSync(tmp, JSON.stringify(config, null, 2) + '\n');
  renameSync(tmp, file);
  return file;
}
