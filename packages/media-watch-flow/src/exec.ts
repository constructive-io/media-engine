import { spawn } from 'child_process';

import type { Executor, PlaceConfig } from './config';

export interface Ran { code: number; stdout: string; stderr: string; seconds: number; bytes?: Buffer }

/** Run argv, optionally feeding stdin; never throws for a non-zero exit. */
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

/** Run media-engine's `media` with these arguments on an executor. Throws when it fails. */
export async function media(place: PlaceConfig, args: string[], options: { input?: string; executor?: string; graphExecutor?: string; env?: Record<string, string>; timeoutMs?: number } = {}): Promise<Ran> {
  const { name, executor } = executorFor(place, options.executor, options.graphExecutor);
  const env = Object.entries(options.env ?? {}).map(([k, v]) => `${k}=${v}`);
  const prefix = env.length ? ['env', ...env] : [];
  let argv: string[];
  if (executor.local) argv = [...prefix, ...place.media, ...args];
  else if (executor.via?.length) argv = [...executor.via, ...prefix, ...(executor.media ?? place.media), ...args];
  else throw new Error(`executor "${name}" is neither local nor reached through a command`);
  const ran = await run(argv, { input: options.input, timeoutMs: options.timeoutMs ?? 15 * 60_000 });
  if (ran.code !== 0) throw new Error(`media ${args.slice(0, 2).join(' ')} failed on ${name} (${ran.code}): ${ran.stderr.trim().split('\n').slice(-3).join(' | ')}`);
  return ran;
}
