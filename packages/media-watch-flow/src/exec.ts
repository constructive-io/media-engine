import { spawn } from 'child_process';

import { MediaClient } from 'media-client';
import { configPath } from 'media-store';

import type { Executor, PlaceConfig } from './config';

export interface Ran { code: number; stdout: string; stderr: string; seconds: number; bytes?: Buffer }

/** Run argv, optionally feeding stdin; never throws for a non-zero exit. (Used to fetch binary pictures and clips from the recorder.) */
export function run(argv: string[], options: { input?: string | Buffer; timeoutMs?: number; binary?: boolean } = {}): Promise<Ran> {
  const started = Date.now();
  return new Promise((done, fail) => {
    const child = spawn(argv[0], argv.slice(1), { stdio: ['pipe', 'pipe', 'pipe'] });
    const out: Buffer[] = [];
    const err: Buffer[] = [];
    const timer = options.timeoutMs ? setTimeout(() => child.kill('SIGTERM'), options.timeoutMs) : undefined;
    child.stdout.on('data', d => out.push(d));
    child.stderr.on('data', d => err.push(d));
    child.on('error', fail);
    child.on('close', code => {
      if (timer) clearTimeout(timer);
      const bytes = Buffer.concat(out);
      done({ code: code ?? -1, stdout: options.binary ? '' : bytes.toString('utf8'), stderr: Buffer.concat(err).toString('utf8'),
        seconds: (Date.now() - started) / 1000, bytes: options.binary ? bytes : undefined });
    });
    child.stdin.end(options.input);
  });
}

/** The executor a step runs on: the node's own, else the graph's, else the place's default. */
export function executorFor(place: PlaceConfig, ...names: (string | undefined)[]): { name: string; executor: Executor } {
  const name = names.find(n => n) ?? place.executors.default;
  const executor = place.executors.hosts[name];
  if (!executor) throw new Error(`no executor named "${name}" in watch-flow.json (have: ${Object.keys(place.executors.hosts).join(', ')})`);
  return { name, executor };
}

/**
 * The typed engine client for an executor. Every call carries the store's config file, so the engine resolves
 * `store://bucket/key` the way this tool does. (A remote executor must see the same config at the same place.)
 */
export function mediaClient(place: PlaceConfig, ...names: (string | undefined)[]): MediaClient {
  const { name, executor } = executorFor(place, ...names);
  const env = { MEDIA_STORE_CONFIG: configPath(place.store.config), MEDIA_STORE_APP: place.store.config.app };
  if (executor.local) return new MediaClient({ command: place.media, env, name });
  if (executor.via?.length) return new MediaClient({ command: executor.media ?? place.media, via: executor.via, env, name });
  throw new Error(`executor "${name}" is neither local nor reached through a command`);
}
