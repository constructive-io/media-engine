/**
 * The current view: what is true now, worked out from the log (§10 of the spec).
 *
 * 1. A withdrawn note and a replaced one are dropped, with their copies. A model or a rule can neither withdraw
 *    nor replace what a person said.
 * 2. The rest are grouped by the question they answer: their kind, the camera, and what each kind is about.
 * 3. Within a group a person beats any model or rule; between people the newer wins; between models the surer,
 *    then the newer. A note loses only where it overlaps one ranking above it that says something else.
 * 4. Every loss is kept as a disagreement.
 */

import { Note, NotesFile } from './types';

export type Interval = [number, number];
const WHOLE: Interval = [-Infinity, Infinity];

/** What each kind is about; a kind not here is about its `who`. */
export const KEYS: Record<string, string[]> = {
  person: ['who', 'value'],
  speaker: [],
  object: ['value.label'],
  scene: [],
  words: [],
  topic: ['value.label'],
  tag: ['value.label'],
  description: [],
  date: [],
  interest: ['value.rank'],
  look: ['who'],
  crop: ['value.aspect'],
  still: ['value.use'],
  camera: ['value.camera'],
  moment: ['value.label'],
  cut: ['value.at'],
  avoid: ['who'],
  quality: ['value.aspect'],
  filler: [],
  verdict: [],
  pair: ['value.better', 'value.worse'],
  correction: ['value.what'],
  posted: ['value.where'],
  result: [],
  rating: [],
  comment: [],
  metadata: ['value.source'],
  permission: ['who', 'value.for'],
  private: ['value.level']
};
const DEFAULT_KEY = ['who'];
export const DEFAULT_SURE = 0.5;

/** One way of writing a JSON value, the same in every implementation: keys sorted, whole numbers with no point. */
export function canonical(value: unknown): string {
  if (value === null || value === undefined) return 'null';
  if (value === true) return 'true';
  if (value === false) return 'false';
  if (typeof value === 'number') return Number.isFinite(value) ? String(value) : 'null';
  if (typeof value === 'string') return str(value);
  if (Array.isArray(value)) return '[' + value.map(canonical).join(',') + ']';
  const obj = value as Record<string, unknown>;
  return '{' + Object.keys(obj).sort().map((key) => str(key) + ':' + canonical(obj[key])).join(',') + '}';
}

function str(text: string): string {
  let out = '"';
  for (const letter of text) {
    const code = letter.codePointAt(0) as number;
    if (letter === '"') out += '\\"';
    else if (letter === '\\') out += '\\\\';
    else if (code < 0x20) out += '\\u' + code.toString(16).padStart(4, '0');
    else out += letter;
  }
  return out + '"';
}

export const author = (note: Note): string =>
  note.by.startsWith('app:') && note.for ? (note.for as string) : note.by;
export const byPerson = (note: Note): boolean => author(note).startsWith('person:');

export function key(note: Note): string {
  const where = note.where ?? {};
  const value = note.value ?? {};
  let parts: unknown[] = [note.kind, where.camera ?? null];
  for (const name of KEYS[note.kind] ?? DEFAULT_KEY) {
    if (name === 'who') parts.push([...(note.who ?? [])].sort());
    else if (name === 'value') parts.push(Object.keys(value).sort());
    else {
      const field = name.slice('value.'.length);
      let got = value[field];
      if (note.kind === 'interest' && field === 'rank' && got === undefined) got = 1;
      parts.push(got ?? null);
    }
  }
  if (note.kind === 'rating' || note.kind === 'moment') parts.push(note.when !== undefined && note.when !== null);
  if (note.kind === 'rating') {
    const place: Record<string, unknown> = {};
    for (const [name, one] of Object.entries(where)) if (name !== 'camera') place[name] = one;
    parts.push(Object.keys(place).length ? place : null);
  }
  if (note.kind === 'comment') parts.push(note.id);
  if (note.kind === 'pair') parts = [...parts.slice(0, 2), ...parts.slice(2).map(String).sort()];
  return canonical(parts);
}

export function claim(note: Note): string {
  const where: Record<string, unknown> = {};
  for (const [name, place] of Object.entries(note.where ?? {})) if (name !== 'camera') where[name] = place;
  return canonical({
    sign: note.sign ?? 1,
    value: note.value ?? {},
    where: Object.keys(where).length ? where : null,
    who: [...(note.who ?? [])].sort()
  });
}

const stamp = (note: Note): number => Date.parse(note.at);

function sureness(note: Note): number {
  if (note.sure !== undefined) return note.sure;
  if (byPerson(note) || note.by.startsWith('engine:')) return 1;
  return DEFAULT_SURE;
}

/** Negative when `a` ranks above `b`. */
function compareRank(a: Note, b: Note): number {
  const ta = byPerson(a) ? 2 : 1;
  const tb = byPerson(b) ? 2 : 1;
  if (ta !== tb) return tb - ta;
  if (ta === 1 && sureness(a) !== sureness(b)) return sureness(b) - sureness(a);
  if (stamp(a) !== stamp(b)) return stamp(b) - stamp(a);
  return a.id < b.id ? 1 : a.id > b.id ? -1 : 0;
}

export const interval = (note: Note): Interval => (note.when ? [note.when[0], note.when[1]] : WHOLE);

export function overlap(a: Interval, b: Interval): Interval | undefined {
  const start = Math.max(a[0], b[0]);
  const end = Math.min(a[1], b[1]);
  if (start < end) return [start, end];
  if (start === end && (a[0] === a[1] || b[0] === b[1])) return [start, end];
  return undefined;
}

export function subtract(pieces: Interval[], cut: Interval): Interval[] {
  const out: Interval[] = [];
  for (const piece of pieces) {
    const met = overlap(piece, cut);
    if (!met) {
      out.push(piece);
      continue;
    }
    if (piece[0] === piece[1]) continue;
    if (piece[0] < met[0]) out.push([piece[0], met[0]]);
    if (met[1] < piece[1]) out.push([met[1], piece[1]]);
  }
  return out;
}

export interface Standing {
  note: Note;
  spans: Interval[];
}
export interface Disagreement {
  kind: string;
  winner: Note;
  loser: Note;
  when: Interval;
}
export interface View {
  standing: Standing[];
  overruled: { note: Note; by: string[] }[];
  withdrawn: Note[];
  replaced: { note: Note; by: string }[];
  disagreements: Disagreement[];
}

const ends = (span: Interval): (number | null)[] => span.map((end) => (Number.isFinite(end) ? end : null));

/** The view in the form the conformance files hold. */
export function viewJson(view: View): Record<string, unknown> {
  return {
    standing: view.standing.map((one) => {
      const whole = interval(one.note);
      const trimmed = !(one.spans.length === 1 && one.spans[0][0] === whole[0] && one.spans[0][1] === whole[1]);
      return { id: one.note.id, when: !one.note.when && !trimmed ? null : one.spans.map(ends) };
    }),
    overruled: view.overruled.map((one) => ({ id: one.note.id, by: one.by })),
    withdrawn: view.withdrawn.map((note) => note.id),
    replaced: view.replaced.map((one) => ({ id: one.note.id, by: one.by })),
    disagreements: view.disagreements.map((one) => ({
      kind: one.kind,
      winner: one.winner.id,
      loser: one.loser.id,
      when: one.when[0] === -Infinity && one.when[1] === Infinity ? null : ends(one.when)
    }))
  };
}

/** Which notes are withdrawn (id to the note that did it) and which replaced (id to the replacing id). */
export function dropped(notes: Note[]): { withdrawn: Map<string, Note>; replaced: Map<string, string> } {
  const byId = new Map(notes.map((note) => [note.id, note]));
  const withdrawn = new Map<string, Note>();
  const replaced = new Map<string, string>();
  const later = (a: Note, b: Note): boolean => stamp(a) > stamp(b) || (stamp(a) === stamp(b) && a.id > b.id);
  for (const note of notes) {
    const targets: [string, string][] = [
      ...(note.withdraws ?? []).map((id): [string, string] => [id, 'withdraws']),
      ...(note.replaces ?? []).map((id): [string, string] => [id, 'replaces'])
    ];
    for (const [target, how] of targets) {
      const old = byId.get(target);
      if (!old || old.id === note.id) continue;
      if (byPerson(old) && !byPerson(note)) continue;
      if (how === 'withdraws') {
        if (!withdrawn.has(target)) withdrawn.set(target, note);
      } else if (later(note, old) && !replaced.has(target)) {
        replaced.set(target, note.id);
      }
    }
  }
  const gone = new Set([...withdrawn.keys(), ...replaced.keys()]);
  let changed = true;
  while (changed) {
    changed = false;
    for (const note of notes) {
      const source = note.via?.note;
      if (source && gone.has(source) && !gone.has(note.id)) {
        withdrawn.set(note.id, byId.get(source) as Note);
        gone.add(note.id);
        changed = true;
      }
    }
  }
  return { withdrawn, replaced };
}

export interface ViewOptions {
  when?: [number, number];
  kinds?: string[];
}

/** The current view of a notes file, or of any notes in one clock. */
export function view(notes: NotesFile | Note[], options: ViewOptions = {}): View {
  const log = Array.isArray(notes) ? notes : notes.notes;
  const { withdrawn, replaced } = dropped(log);
  const result: View = { standing: [], overruled: [], withdrawn: [], replaced: [], disagreements: [] };
  const live: Note[] = [];
  for (const note of log) {
    if (replaced.has(note.id)) result.replaced.push({ note, by: replaced.get(note.id) as string });
    else if (withdrawn.has(note.id)) result.withdrawn.push(note);
    else if (note.kind === 'withdraw' || (note.withdraws && note.withdraws.length)) continue;
    else live.push(note);
  }
  const groups = new Map<string, Note[]>();
  for (const note of live) {
    const k = key(note);
    groups.set(k, [...(groups.get(k) ?? []), note]);
  }
  const outcome = new Map<string, { pieces: Interval[]; by: string[] }>();
  for (const group of groups.values()) {
    const ranked = [...group].sort(compareRank);
    const above: { note: Note; spans: Interval[] }[] = [];
    for (const note of ranked) {
      let pieces: Interval[] = [interval(note)];
      const by: string[] = [];
      const said = claim(note);
      for (const winner of above) {
        if (claim(winner.note) === said) continue;
        for (const span of winner.spans) {
          for (const piece of pieces) {
            const met = overlap(piece, span);
            if (!met) continue;
            result.disagreements.push({ kind: note.kind, winner: winner.note, loser: note, when: met });
            if (!by.includes(winner.note.id)) by.push(winner.note.id);
          }
          pieces = subtract(pieces, span);
        }
      }
      outcome.set(note.id, { pieces, by });
      if (pieces.length) above.push({ note, spans: pieces });
    }
  }
  for (const note of live) {
    const { pieces, by } = outcome.get(note.id) as { pieces: Interval[]; by: string[] };
    if (pieces.length) result.standing.push({ note, spans: pieces });
    else result.overruled.push({ note, by });
  }
  const order = new Map(log.map((note, n) => [note.id, n]));
  result.disagreements.sort(
    (a, b) =>
      (order.get(a.loser.id) as number) - (order.get(b.loser.id) as number) ||
      (order.get(a.winner.id) as number) - (order.get(b.winner.id) as number) ||
      a.when[0] - b.when[0] ||
      a.when[1] - b.when[1]
  );
  return narrowed(result, options);
}

function narrowed(result: View, { when, kinds }: ViewOptions): View {
  if (!when && !kinds) return result;
  const keep = (note: Note, spans?: Interval[]): boolean => {
    if (kinds && !kinds.includes(note.kind)) return false;
    if (!when) return true;
    return (spans ?? [interval(note)]).some((span) => overlap(span, [when[0], when[1]]));
  };
  return {
    standing: result.standing.filter((one) => keep(one.note, one.spans)),
    overruled: result.overruled.filter((one) => keep(one.note)),
    withdrawn: result.withdrawn.filter((note) => keep(note)),
    replaced: result.replaced.filter((one) => keep(one.note)),
    disagreements: result.disagreements.filter(
      (one) => (!kinds || kinds.includes(one.kind)) && (!when || overlap(one.when, [when[0], when[1]]))
    )
  };
}
