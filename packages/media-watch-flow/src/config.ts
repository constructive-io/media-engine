import { existsSync, readFileSync } from 'fs';
import { dirname, isAbsolute, join, resolve } from 'path';
import { homedir } from 'os';

import { appstash, AppStashResult } from 'appstash';
import { configPath, MediaStore } from 'media-store';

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

/**
 * A trigger makes tickets. `poll` asks a source (a recorder) for what is new each run; `schedule` makes a ticket of
 * its own every `every_s` seconds (a stub: nothing is routed from it until a graph is named in `routes`).
 */
export interface TriggerConfig {
  name: string;
  kind: 'poll' | 'schedule';
  /** poll: the name of a source in the store config (`sources`). */
  source?: string;
  /** The ticket kind it makes (default `security`). */
  ticket_kind?: string;
  every_s?: number;
  enabled?: boolean;
}

/** What happens to a ticket of a kind: triaged by the rules (`triage`), or run straight through a named graph. */
export interface Route { triage?: boolean; graph?: string }

export interface PlaceConfig {
  name: string;
  dir: string;
  /** The application storage: appstash's folders, the buckets and their policies, one config Python reads too. */
  store: MediaStore;
  /** Where pictures can be dropped by hand (with a sidecar). Inside the store's data folder. */
  drop: string;
  database: string;
  timezone: string;
  media: string[];
  cameras: CameraInfo[];
  topology: Topology;
  topologyPath: string;
  triage: TriageConfig;
  graphsDir: string;
  frigate: { url: string; via: string[]; stills_per_event: number; lookback_s: number; first_lookback_s: number; settle_s: number; max_events: number };
  retention: { discarded_days: number; escalated_days: number; min_free_gb: number };
  escalation: { max_per_run: number; max_depth: number };
  triggers: TriggerConfig[];
  routes: Record<string, Route>;
  /** The old data folder this place used before storage moved into the store, for `storage migrate`. */
  legacy?: { data: string; bucket: string };
  /** `default` names one of `hosts`; a graph's meta.executor or a node's executor prop overrides it. */
  executors: { default: string; hosts: Record<string, Executor> };
  dirs: AppStashResult;
}

/** The consumer name the store keeps this tool's own settings under. */
export const CONSUMER = 'media-watch-flow';

export const home = (p: string) => (p && p.startsWith('~/') ? join(homedir(), p.slice(2)) : p);
const readJson = (path: string): any => JSON.parse(readFileSync(path, 'utf8'));

export const DEFAULT_TRIGGERS: TriggerConfig[] = [{ name: 'frigate-events', kind: 'poll', source: 'frigate', ticket_kind: 'security', enabled: true }];
export const DEFAULT_ROUTES: Record<string, Route> = { security: { triage: true } };

/** Read a place's watch-flow.json and the camera, topology and rules files it names. */
export function loadPlace(configPath_: string, options: { baseDir?: string } = {}): PlaceConfig {
  const file = resolve(home(configPath_));
  const dir = dirname(file);
  const raw = readJson(file);
  const at = (p: string) => (isAbsolute(home(p)) ? home(p) : join(dir, p));
  const camerasFile = readJson(at(raw.cameras ?? 'cameras.json'));
  const topologyPath = at(raw.topology ?? 'topology.json');
  const rules = readJson(at(process.env.WATCH_FLOW_RULES ?? raw.rules ?? 'rules.json'));
  const name = raw.name ?? 'media-watch-flow';
  const app = raw.app ?? CONSUMER;
  const dirs = appstash(app, { ensure: true, baseDir: options.baseDir });

  // Defaults from watch-flow.json sit under what setup saved in the store's own config.
  const store = MediaStore.open(app, {
    baseDir: options.baseDir,
    defaults: {
      driver: raw.storage?.driver ?? 'fs',
      minFreeGb: raw.retention?.min_free_gb ?? 5,
      ...(raw.storage?.buckets ? { buckets: raw.storage.buckets } : {}),
      ...(raw.storage?.s3 ? { s3: { region: 'us-east-1', access_key_env: 'STORAGE_ACCESS_KEY_ID', secret_key_env: 'STORAGE_SECRET_ACCESS_KEY', ...raw.storage.s3 } } : {})
    }
  });
  if (!store.config.sources.frigate) store.config.sources.frigate = { type: 'frigate' };
  if (!existsSync(configPath(store.config))) store.save(); // so the Python engine can read it from the first run
  const mine = store.config.extra?.[CONSUMER] ?? {};
  const source = store.config.sources.frigate;
  const { type: _t, enabled: _e, ...frigateSaved } = source as Record<string, any>;
  const media = (raw.media ?? ['media']).map((part: string, i: number) => (i === 0 && part.includes('/') ? at(part) : part));
  return {
    name,
    dir,
    store,
    drop: join(store.config.dirs.data, 'drop'),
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
    frigate: {
      url: 'http://127.0.0.1:5000', via: [], stills_per_event: 2, lookback_s: 900, first_lookback_s: 600, settle_s: 15, max_events: 40,
      ...(raw.frigate ?? {}), ...frigateSaved
    },
    retention: {
      discarded_days: mine.retention?.discarded_days ?? raw.retention?.discarded_days ?? 3,
      escalated_days: mine.retention?.escalated_days ?? raw.retention?.escalated_days ?? 14,
      min_free_gb: store.config.minFreeGb
    },
    escalation: { max_per_run: raw.escalation?.max_per_run ?? 2, max_depth: raw.escalation?.max_depth ?? 4 },
    triggers: (raw.triggers ?? DEFAULT_TRIGGERS) as TriggerConfig[],
    routes: { ...DEFAULT_ROUTES, ...(raw.routes ?? {}) },
    legacy: raw.legacy_data ? { data: home(raw.legacy_data), bucket: raw.legacy_bucket ?? name } : undefined,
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
