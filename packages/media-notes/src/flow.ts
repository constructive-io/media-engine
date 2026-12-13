/**
 * Notes on an output, carried back to what it was made from (§9.2 of the spec). `flowBack(note, output)` gives,
 * for each source, the notes to add to it: in its clock and frame, marked `via` the output and the note. Pure: it
 * reads and writes nothing.
 */

import { middle, outToSrc, timeToSrc, whereToSrc } from './clocks';
import { checkNote } from './model';
import { Note, NotesFile, Source, Span, Where } from './types';
import { newId } from './ulid';
import { canonical } from './view';

export const SAME = ['avoid', 'camera', 'crop', 'cut', 'filler', 'interest', 'look', 'moment', 'object', 'permission',
  'person', 'quality', 'rating', 'scene', 'speaker', 'still', 'topic'];
export const CONVERTED = ['verdict', 'pair', 'correction'];
export const ROLES = ['picture', 'sound'];
const PICTURE = ['camera', 'crop', 'interest', 'look', 'object', 'scene', 'still'];
const SOUND = ['filler'];
export const PAIR_SURE = 0.5;

export interface Flowed {
  source: Pick<Source, 'hash' | 'name' | 'role'>;
  notes: Note[];
}

interface Made {
  note: Record<string, unknown>;
  when?: Span;
  where?: Where;
  instant?: number;
}

function soundOrPicture(note: Note): string | undefined {
  const value = note.value ?? {};
  if (PICTURE.includes(note.kind)) return 'picture';
  if (SOUND.includes(note.kind)) return 'sound';
  if (note.kind === 'quality') return ['sound', 'noise', 'wind'].includes(String(value.aspect)) ? 'sound' : 'picture';
  if (note.kind === 'person') {
    if (value.heard && !value.seen) return 'sound';
    if (value.seen && !value.heard) return 'picture';
  }
  return undefined;
}

interface CopyOptions {
  kind?: string;
  when?: Span | null;
  where?: Where | null;
  who?: string[];
  value?: Record<string, unknown>;
  sign?: number | null;
  sure?: number | null;
}

function copy(note: Note, options: CopyOptions = {}): Made {
  const out: Record<string, unknown> = { at: note.at, by: note.by };
  if (note.for) out.for = note.for;
  out.kind = options.kind ?? note.kind;
  const who = options.who ?? note.who ?? [];
  if (who.length) out.who = [...who];
  out.value = { ...(options.value ?? note.value ?? {}) };
  const sign = 'sign' in options ? options.sign : note.sign;
  if (sign !== undefined && sign !== null) out.sign = sign;
  const sure = 'sure' in options ? options.sure : note.sure;
  if (sure !== undefined && sure !== null) out.sure = sure;
  if (note.why !== undefined) out.why = note.why;
  if (note.context !== undefined) out.context = note.context;
  return {
    note: out,
    when: 'when' in options ? options.when ?? undefined : note.when,
    where: 'where' in options ? options.where ?? undefined : note.where
  };
}

function framing(note: Note, value: unknown, sign: number): Made | undefined {
  if (typeof value === 'string' && value.startsWith('follow:')) {
    return copy(note, { kind: 'look', who: [value.slice('follow:'.length)], where: null, value: {}, sign });
  }
  if (value && typeof value === 'object' && ['box', 'point', 'track', 'crop'].some((name) => name in value)) {
    return copy(note, { kind: 'look', who: [], where: value as Where, value: {}, sign });
  }
  return undefined;
}

function converted(note: Note, output: NotesFile): Made[] {
  const value = note.value ?? {};
  if (note.kind === 'verdict') {
    const said = value.value;
    if (said !== 'keep' && said !== 'kill') return [];
    const carried: Record<string, unknown> = { label: 'cut', verdict: said };
    for (const name of ['stars', 'reasons']) if (name in value) carried[name] = value[name];
    return [copy(note, { kind: 'moment', value: carried, sign: said === 'keep' ? 1 : -1, where: null })];
  }
  if (note.kind === 'pair') {
    const hash = output.subject.hash;
    const sign = hash && hash === value.better ? 1 : hash && hash === value.worse ? -1 : 0;
    if (!sign) return [];
    const sure = PAIR_SURE * (note.sure ?? 1);
    return [copy(note, { kind: 'moment', value: { label: 'pair', better: value.better, worse: value.worse }, sign, sure, where: null })];
  }
  if (note.kind === 'correction') {
    if (value.what === 'frame') {
      return [framing(note, value.should, 1), framing(note, value.was, -1)].filter((one): one is Made => !!one);
    }
    if (value.what === 'camera') {
      const made: Made[] = [];
      for (const [name, sign] of [['should', 1], ['was', -1]] as [string, number][]) {
        const camera = value[name];
        if (typeof camera === 'string' && camera) {
          made.push(copy(note, { kind: 'camera', value: { camera }, sign, where: null, who: [] }));
        }
      }
      return made;
    }
    if (value.what === 'span') {
      const was = value.was;
      const should = value.should;
      if (!(Array.isArray(was) && Array.isArray(should) && was.length === 2 && should.length === 2)) return [];
      const made: Made[] = [];
      for (const [end, at] of [[0, 'in'], [1, 'out']] as [number, string][]) {
        if (was[end] === null || should[end] === null || was[end] === should[end]) continue;
        for (const [t, sign] of [[should[end], 1], [was[end], -1]] as [number, number][]) {
          const one = copy(note, { kind: 'cut', value: { at }, sign, where: null, who: [] });
          one.instant = Number(t);
          made.push(one);
        }
      }
      return made;
    }
  }
  return [];
}

function forRole(made: Made, note: Note, role: string): boolean {
  const kind = made.note.kind as string;
  const only = kind === note.kind ? soundOrPicture(note) : ['look', 'camera'].includes(kind) ? 'picture' : undefined;
  return only === undefined || only === role;
}

const ORDER = ['id', 'at', 'by', 'for', 'kind', 'when', 'where', 'who', 'value', 'sign', 'sure', 'why', 'context', 'via'];

function finish(made: Made, output: NotesFile, note: Note, source: Source, id: () => string): Note[] {
  const role = source.role;
  const kind = made.note.kind as string;
  let stretches: (Span | undefined)[];
  if (made.instant !== undefined) {
    const mapped = timeToSrc(made.instant, source);
    stretches = mapped === undefined ? [undefined] : [[mapped, mapped]];
  } else {
    stretches = outToSrc(made.when, source) ?? [undefined];
  }
  const out: Note[] = [];
  for (const stretch of stretches) {
    const one: Record<string, unknown> = { ...made.note };
    if (stretch) one.when = [stretch[0], stretch[1]];
    if (made.where) {
      if (role !== 'picture') {
        if (kind === 'look' || kind === 'crop') continue;
      } else {
        const at = made.instant === undefined ? middle(made.when) : made.instant;
        const carried = whereToSrc(made.where, source, at);
        if (!carried && (kind === 'look' || kind === 'crop')) continue;
        if (carried) one.where = carried;
      }
    }
    one.via = {
      from: output.subject.hash ?? '',
      note: note.id,
      mapped: stretch || made.instant !== undefined ? 'origin.spans' : 'origin'
    };
    const ordered: Record<string, unknown> = {};
    for (const name of ORDER) if (name in one) ordered[name] = one[name];
    ordered.id = id();
    out.push(ordered as unknown as Note);
  }
  return out;
}

const sameNote = (note: Note): string => {
  const { id, ...rest } = note;
  void id;
  return canonical(rest);
};

/**
 * The notes `note`, said of `output`, adds to each of its sources. `held` is what each source's notes file holds
 * already, by hash, to find the copies a withdraw or a replace takes back.
 */
export function flowBack(
  given: Note | Record<string, unknown>,
  output: NotesFile,
  options: { held?: Record<string, Note[]>; newId?: () => string } = {}
): Flowed[] {
  const note = checkNote(given);
  const hash = output.subject.hash;
  if (!output.origin || !hash) return [];
  const held = options.held ?? {};
  const id = options.newId ?? (() => newId());
  const takenBack = [...(note.withdraws ?? []), ...(note.replaces ?? [])];
  const result: Flowed[] = [];
  const seen = new Map<string, Flowed>();
  for (const source of output.origin.from ?? []) {
    const role = source.role ?? '';
    if (!ROLES.includes(role)) continue;
    const name = source.hash ?? source.name ?? '';
    let made: Made[] = [];
    const withdrawing = !!(note.withdraws && note.withdraws.length);
    if (SAME.includes(note.kind) && !withdrawing) made = [copy(note)];
    else if (CONVERTED.includes(note.kind) && !withdrawing) made = converted(note, output);
    made = made.filter((one) => forRole(one, note, role));
    const placed: Note[] = [];
    for (const one of made) placed.push(...finish(one, output, note, source, id));
    const oldCopies = (held[source.hash ?? ''] ?? [])
      .filter((one) => one.via && one.via.from === hash && takenBack.includes(one.via.note))
      .map((one) => one.id);
    if (oldCopies.length && placed.length && note.replaces && note.replaces.length) {
      for (const one of placed) one.replaces = [...oldCopies];
    } else if (oldCopies.length) {
      const withdraw: Record<string, unknown> = { id: id(), at: note.at, by: note.by };
      if (note.for) withdraw.for = note.for;
      Object.assign(withdraw, {
        kind: 'withdraw',
        value: {},
        withdraws: [...oldCopies],
        via: { from: hash, note: note.id, mapped: 'origin' }
      });
      placed.push(withdraw as unknown as Note);
    }
    if (!placed.length) continue;
    const already = seen.get(name);
    if (already) {
      const have = new Set(already.notes.map(sameNote));
      already.notes.push(...placed.filter((one) => !have.has(sameNote(one))));
      continue;
    }
    const source3: Flowed['source'] = {};
    for (const key of ['hash', 'name', 'role'] as const) if (source[key] !== undefined) source3[key] = source[key];
    const flowed: Flowed = { source: source3, notes: placed };
    seen.set(name, flowed);
    result.push(flowed);
  }
  return result;
}
