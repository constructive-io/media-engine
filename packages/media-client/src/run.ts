import { spawn } from 'child_process';

/** The engine's command failed, timed out, or could not start. */
export class MediaError extends Error {
  constructor(message: string, readonly details: { args: string[]; code: number | null; stderr: string; timedOut: boolean; executor?: string }) {
    super(message);
    this.name = 'MediaError';
  }
  get timedOut() { return this.details.timedOut; }
  get code() { return this.details.code; }
  get stderr() { return this.details.stderr; }
}

export interface Ran { stdout: string; stderr: string; seconds: number }

export interface RunOptions {
  input?: string;
  /** Kill the command after this long (default 15 minutes). It is sent SIGTERM, then SIGKILL after five seconds. */
  timeoutMs?: number;
  env?: Record<string, string>;
}

const KILL_GRACE_MS = 5000;

/** Spawn argv, feed it stdin, collect stdout and stderr. Rejects with a MediaError on a bad exit, a timeout or a failure to start. */
export function runCommand(argv: string[], options: RunOptions = {}, label: string[] = argv): Promise<Ran> {
  const started = Date.now();
  const timeoutMs = options.timeoutMs ?? 15 * 60_000;
  return new Promise((resolve, reject) => {
    const child = spawn(argv[0], argv.slice(1), { stdio: ['pipe', 'pipe', 'pipe'], env: { ...process.env, ...options.env } });
    const out: Buffer[] = [];
    const err: Buffer[] = [];
    let timedOut = false;
    let killer: ReturnType<typeof setTimeout> | undefined;
    const timer = setTimeout(() => {
      timedOut = true;
      child.kill('SIGTERM');
      killer = setTimeout(() => child.kill('SIGKILL'), KILL_GRACE_MS);
    }, timeoutMs);
    const done = () => { clearTimeout(timer); if (killer) clearTimeout(killer); };
    child.stdout.on('data', d => out.push(d));
    child.stderr.on('data', d => err.push(d));
    child.stdin.on('error', () => { /* the command may exit before reading its input */ });
    child.on('error', error => {
      done();
      reject(new MediaError(`could not start ${argv[0]}: ${error.message}`, { args: label, code: null, stderr: '', timedOut: false }));
    });
    child.on('close', code => {
      done();
      const stdout = Buffer.concat(out).toString('utf8');
      const stderr = Buffer.concat(err).toString('utf8');
      const seconds = (Date.now() - started) / 1000;
      if (timedOut) return reject(new MediaError(`media ${label.slice(0, 2).join(' ')} timed out after ${Math.round(timeoutMs / 1000)} s`, { args: label, code, stderr, timedOut: true }));
      if (code !== 0) {
        const tail = stderr.trim().split('\n').slice(-3).join(' | ');
        return reject(new MediaError(`media ${label.slice(0, 2).join(' ')} failed (${code}): ${tail}`, { args: label, code, stderr, timedOut: false }));
      }
      resolve({ stdout, stderr, seconds });
    });
    child.stdin.end(options.input);
  });
}
