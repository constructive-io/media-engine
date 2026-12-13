import { existsSync, readFileSync } from 'fs';
import { homedir } from 'os';
import { dirname, isAbsolute, join, resolve } from 'path';

import { appstash, AppStashResult } from 'appstash';

/** Where a step runs: this machine, or another reached by a command prefix (e.g. ["ssh", "host"]). */
export interface Executor {
  local?: boolean;
  via?: string[];
  /** The media command on that machine, when it differs. */
  media?: string[];
}

export interface CameraInfo { slug: string; frigate?: string; name?: string; disabled?: string }
export interface TopologyLink { cameras: [string, string]; least_s: number; most_s: number }
export interface Topology { links: TopologyLink[]; unlinked_most_s?: number; same_camera_most_s?: number }

export interface RuleConfig {
  name: string;
  kind: 'flagged' | 'quiet_hours' | 'linger' | 'returns' | 'unknown_face';
  escalate: string;
  enabled?: boolean;
  [key: string]: any;
}

export interface TriageConfig {
  person_min_score: number;
  clear_face_px: number;
  /** In order: the first that matches names the escalation graph; every match goes in the reason. */
  rules: RuleConfig[];
}

/** An S3-style object store: a folder on this machine (driver fs) or any S3 API such as RustFS (driver s3). */
export interface StorageConfig {
  driver: 'fs' | 's3';
  bucket: string;
  /** fs: the folder buckets live in. s3: a cache folder objects are fetched into for the models. */
  root: string;
  s3?: { provider: 's3' | 'minio' | 'rustfs' | 'r2' | 'gcs' | 'spaces'; endpoint?: string; region: string; access_key_env: string; secret_key_env: string };
}

export interface PlaceConfig {
  name: string;
  dir: string;
  /** The working folder: the drop folder (inbox/), the engine's stills/ and scratch/. */
  data: string;
  database: string;
  timezone: string;
  media: string[];
  cameras: CameraInfo[];
  topology: Topology;
  topologyPath: string;
  triage: TriageConfig;
  graphsDir: string;
  storage: StorageConfig;
  frigate: { url: string; via: string[]; stills_per_event: number; lookback_s: number; first_lookback_s: number; settle_s: number; max_events: number };
  retention: { discarded_days: number; escalated_days: number; min_free_gb: number };
  escalation: { max_per_run: number; max_depth: number };
  /** `default` names one of `hosts`; a graph's meta.executor or a node's executor prop overrides it. */
  executors: { default: string; hosts: Record<string, Executor> };
  dirs: AppStashResult;
}

export const home = (p: string) => (p && p.startsWith('~/') ? join(homedir(), p.slice(2)) : p);
const readJson = (path: string): any => JSON.parse(readFileSync(path, 'utf8'));

/** Read a place's watch-flow.json and the camera, topology and rules files it names. */
export function loadPlace(configPath: string): PlaceConfig {
  const file = resolve(home(configPath));
  const dir = dirname(file);
  const raw = readJson(file);
  const at = (p: string) => (isAbsolute(home(p)) ? home(p) : join(dir, p));
  const camerasFile = readJson(at(raw.cameras ?? 'cameras.json'));
  const topologyPath = at(raw.topology ?? 'topology.json');
  const rules = readJson(at(process.env.WATCH_FLOW_RULES ?? raw.rules ?? 'rules.json'));
  const name = raw.name ?? 'media-watch-flow';
  const dirs = appstash('media-watch-flow', { ensure: true });
  const data = home(process.env.WATCH_FLOW_DATA ?? raw.data ?? join(dirs.data, name));
  const media = (raw.media ?? ['media']).map((part: string, i: number) => (i === 0 && part.includes('/') ? at(part) : part));
  return {
    name,
    dir,
    data,
    database: process.env[raw.database_env ?? 'WATCH_FLOW_DATABASE_URL'] ?? raw.database ?? 'postgres://postgres:password@localhost:5432/watch',
    timezone: raw.timezone ?? Intl.DateTimeFormat().resolvedOptions().timeZone,
    media,
    cameras: camerasFile.cameras ?? camerasFile,
    topology: readJson(topologyPath),
    topologyPath,
    triage: {
      person_min_score: rules.triage?.person_min_score ?? 0.5,
      clear_face_px: rules.triage?.clear_face_px ?? 80,
      rules: rules.triage?.rules ?? []
    },
    graphsDir: at(raw.graphs ?? 'graphs'),
    storage: {
      driver: raw.storage?.driver ?? 'fs',
      bucket: raw.storage?.bucket ?? name,
      root: home(raw.storage?.root ?? join(data, 'objects')),
      s3: raw.storage?.s3 ? { region: 'us-east-1', access_key_env: 'STORAGE_ACCESS_KEY_ID', secret_key_env: 'STORAGE_SECRET_ACCESS_KEY', ...raw.storage.s3 } : undefined
    },
    frigate: {
      url: raw.frigate?.url ?? 'http://127.0.0.1:5000',
      via: raw.frigate?.via ?? [],
      stills_per_event: raw.frigate?.stills_per_event ?? 2,
      lookback_s: raw.frigate?.lookback_s ?? 900,
      first_lookback_s: raw.frigate?.first_lookback_s ?? 600,
      settle_s: raw.frigate?.settle_s ?? 15,
      max_events: raw.frigate?.max_events ?? 40
    },
    retention: {
      discarded_days: raw.retention?.discarded_days ?? 3,
      escalated_days: raw.retention?.escalated_days ?? 14,
      min_free_gb: raw.retention?.min_free_gb ?? 5
    },
    escalation: { max_per_run: raw.escalation?.max_per_run ?? 2, max_depth: raw.escalation?.max_depth ?? 4 },
    executors: { default: raw.executors?.default ?? 'local', hosts: { local: { local: true }, ...(raw.executors?.hosts ?? {}) } },
    dirs
  };
}

/** The place config named on the command line, in WATCH_FLOW_CONFIG, or ./watch-flow.json. */
export function findPlace(given?: string): PlaceConfig {
  const path = given ?? process.env.WATCH_FLOW_CONFIG ?? 'watch-flow.json';
  if (!existsSync(home(path))) throw new Error(`no place config at ${path} (pass --config or set WATCH_FLOW_CONFIG)`);
  return loadPlace(path);
}

export function recorderName(place: PlaceConfig, slug: string): string {
  return place.cameras.find(c => c.slug === slug)?.frigate ?? slug;
}

/** A camera's slug from its slug or recorder name; undefined for one that is unknown or switched off. */
export function slugOf(place: PlaceConfig, name: string): string | undefined {
  const found = place.cameras.find(c => c.frigate === name || c.slug === name);
  return found && !found.disabled ? found.slug : undefined;
}
