import { MediaError, Ran, runCommand } from './run';

/** Where the engine runs: this machine, or another reached through a command prefix such as `['ssh', 'host']`. */
export interface Target {
  /** The `media` command (default `['media']`); a path to a wrapper script is fine. */
  command?: string[];
  /** Words put in front, to run it on another machine. */
  via?: string[];
  env?: Record<string, string>;
  name?: string;
}

export interface CallOptions { timeoutMs?: number; env?: Record<string, string> }

export interface StillInput { key?: string; path: string; camera: string; at: number | string; project?: string }
export interface Person { sighting: string; box: number[]; score: number | null; reid: boolean }
export interface Face { face: string; box: number[]; score: number | null; pixels: number; clear: boolean; named: string | null; suggested: string | null; likeness: number | null; group: number | null }
export interface ProbedStill { key: string | null; asset: string; path: string; width: number; height: number; at: string; people: Person[]; faces: Face[] }
export interface ProbeResult { stills: ProbedStill[]; looked?: number; notes: string[]; failed: string[] }
export interface TraceStep { camera: string; from?: string; to?: string; [field: string]: unknown }
export interface Timed<T> { value: T; seconds: number; output: string }

const isoOf = (t: number | string) => (typeof t === 'number' ? new Date(t * 1000).toISOString() : t);
const lastLine = (s: string) => s.trim().split('\n').pop() ?? '';
const flags = (name: string, values: string[]) => values.flatMap(v => [name, v]);

/**
 * The engine's command line as typed functions. Each one spawns `media watch ...`, parses what it printed and
 * returns it; failures and timeouts come back as one MediaError. Paths may be `store://bucket/key` references:
 * the engine resolves them through the shared media-store config.
 */
export class MediaClient {
  constructor(private target: Target = {}) {}

  get name() { return this.target.name ?? (this.target.via?.length ? this.target.via.join(' ') : 'local'); }

  /** Run any `media` command; the typed functions below are built on it. */
  async run(args: string[], options: CallOptions & { input?: string } = {}): Promise<Ran> {
    const env = { ...this.target.env, ...options.env };
    const remote = !!this.target.via?.length;
    const prefix = Object.keys(env).length && remote ? ['env', ...Object.entries(env).map(([k, v]) => `${k}=${v}`)] : [];
    const media = this.target.command ?? ['media'];
    const argv = remote ? [...this.target.via, ...prefix, ...media, ...args] : [...media, ...args];
    try {
      return await runCommand(argv, { input: options.input, timeoutMs: options.timeoutMs, env: remote ? undefined : env }, args);
    } catch (error) {
      if (error instanceof MediaError) throw new MediaError(`${error.message} [on ${this.name}]`, { ...error.details, executor: this.name });
      throw error;
    }
  }

  /** `media watch probe`: put stills on record and report the people and faces in each. */
  async probe(stills: StillInput[], options: CallOptions & { faces?: boolean; plates?: boolean; confidence?: number } = {}): Promise<Timed<ProbeResult>> {
    const args = ['watch', 'probe', '--stills', '-'];
    if (options.faces === false) args.push('--no-faces');
    if (options.plates) args.push('--plates');
    if (options.confidence != null) args.push('--confidence', String(options.confidence));
    const ran = await this.run(args, { ...options, input: JSON.stringify(stills) });
    const parsed = parseJson<Partial<ProbeResult>>(lastLine(ran.stdout), 'probe');
    return { value: { stills: parsed.stills ?? [], looked: parsed.looked, notes: parsed.notes ?? [], failed: parsed.failed ?? [] }, seconds: ran.seconds, output: ran.stdout };
  }

  /** `media watch index`: single stills from a recorder's own events. */
  async index(o: { cameras: string[]; since: number | string; until: number | string; into: string; every?: number; most?: number; project?: string }, options: CallOptions = {}): Promise<Timed<{ stills: number }>> {
    const args = ['watch', 'index', ...flags('--camera', o.cameras), '--since', isoOf(o.since), '--until', isoOf(o.until), '--into', o.into];
    if (o.every != null) args.push('--every', String(o.every));
    if (o.most != null) args.push('--most', String(o.most));
    if (o.project) args.push('--project', o.project);
    const ran = await this.run(args, options);
    return { value: { stills: Number(/(\d+) stills from/.exec(ran.stdout)?.[1] ?? 0) }, seconds: ran.seconds, output: ran.stdout };
  }

  /** `media watch add`: stills from a clip, put on record. */
  async add(o: { clip: string; camera: string; start: number | string; into: string; fps?: number; project?: string }, options: CallOptions = {}): Promise<Timed<{ stills: number }>> {
    const args = ['watch', 'add', o.clip, '--camera', o.camera, '--start', isoOf(o.start), '--into', o.into];
    if (o.fps != null) args.push('--fps', String(o.fps));
    if (o.project) args.push('--project', o.project);
    const ran = await this.run(args, options);
    return { value: { stills: Number(/(\d+) stills/.exec(ran.stdout)?.[1] ?? 0) }, seconds: ran.seconds, output: ran.stdout };
  }

  /** `media watch look`: people, how each looks and faces in the stills not yet looked at, then followed into tracks. */
  async look(o: { cameras?: string[]; since?: number | string; until?: number | string; confidence?: number; plates?: boolean; faces?: boolean; device?: string }, options: CallOptions = {}): Promise<Timed<{ summary: string }>> {
    const args = ['watch', 'look', ...flags('--camera', o.cameras ?? [])];
    if (o.since != null) args.push('--since', isoOf(o.since));
    if (o.until != null) args.push('--until', isoOf(o.until));
    if (o.plates === false) args.push('--no-plates');
    if (o.faces === false) args.push('--no-faces');
    if (o.confidence != null) args.push('--confidence', String(o.confidence));
    const env = o.device ? { ...options.env, CONSTRUCTIVE_MEDIA_DEVICE: o.device } : options.env;
    const ran = await this.run(args, { ...options, env });
    return { value: { summary: lastLine(ran.stdout) }, seconds: ran.seconds, output: ran.stdout };
  }

  /** `media watch trace`: a track followed across cameras, within the topology. */
  async trace(o: { track: number | string; topology?: string; within?: number }, options: CallOptions = {}): Promise<Timed<TraceStep[]>> {
    const args = ['watch', 'trace', typeof o.track === 'number' ? `track:${o.track}` : o.track];
    if (o.topology) args.push('--topology', o.topology);
    if (o.within != null) args.push('--within', String(o.within));
    args.push('--json');
    const ran = await this.run(args, options);
    return { value: parseJson<TraceStep[]>(ran.stdout || '[]', 'trace'), seconds: ran.seconds, output: ran.stdout };
  }
}

function parseJson<T>(text: string, what: string): T {
  try { return JSON.parse(text || '{}') as T; } catch { throw new MediaError(`media ${what} printed something that is not JSON: ${text.slice(0, 120)}`, { args: [what], code: 0, stderr: '', timedOut: false }); }
}
