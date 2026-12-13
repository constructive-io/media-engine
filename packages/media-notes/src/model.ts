/**
 * A notes file read and checked. `parse` returns the file, typed, or throws a `NotesError` that lists every
 * problem with the JSON path it is at (`$.notes[3].when: …`). The rules are the schema's and those no schema can
 * say: a span's start is not after its end, a box lies inside the picture, a note's id is used once in a file, a
 * note does not replace itself.
 */

import { CORE_KINDS, NotesFile, Note, SPEC } from './types';

export const ULID = /^[0-9A-HJKMNP-TV-Z]{26}$/;
export const DATETIME = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$/;
export const HASH = /^[a-z][a-z0-9]*:[0-9a-f]{8,128}$/;
const HEX64 = /^[0-9a-f]{64}$/;
const PERSON = /^(persona|cluster):\S+$/;
const BY = /^(person|model|rule|engine|app):\S+$/;
const FOR = /^person:\S+$/;
const KIND = /^[a-z][a-z0-9-]*$/;
const ASPECT = /^[1-9][0-9]*:[1-9][0-9]*$/;
const PARTIAL_DATE = /^\d{4}(-\d{2}(-\d{2}(T.+)?)?)?$/;
const EDGE = 1e-6;
const WHERE_PLACES = ['box', 'point', 'track', 'crop'];

export class NotesError extends Error {
  readonly problems: string[];

  constructor(problems: string[], source?: string) {
    const head = source ? `${source}: ` : '';
    super(problems.length === 1 ? head + problems[0] : `${head}${problems.length} problems:\n  ${problems.join('\n  ')}`);
    this.name = 'NotesError';
    this.problems = problems;
  }
}

type Json = unknown;
type Obj = Record<string, Json>;

const isObject = (value: Json): value is Obj =>
  typeof value === 'object' && value !== null && !Array.isArray(value);
const isNumber = (value: Json): value is number => typeof value === 'number' && Number.isFinite(value);
const num = (value: number): string => String(value);

function what(value: Json): string {
  if (value === null || value === undefined) return 'null';
  if (typeof value === 'boolean') return value ? 'true' : 'false';
  if (typeof value === 'number') return `the number ${num(value)}`;
  if (typeof value === 'string') return `the string '${value}'`;
  if (Array.isArray(value)) return 'a list';
  return 'an object';
}

class Check {
  problems: string[] = [];

  add(path: string, message: string): void {
    this.problems.push(`${path}: ${message}`);
  }

  object(value: Json, path: string): value is Obj {
    if (!isObject(value)) {
      this.add(path, `should be an object, not ${what(value)}`);
      return false;
    }
    return true;
  }

  string(value: Json, path: string, pattern?: RegExp, said = ''): boolean {
    if (typeof value !== 'string') {
      this.add(path, `should be a string, not ${what(value)}`);
      return false;
    }
    if (pattern && !pattern.test(value)) {
      this.add(path, `'${value}' is not ${said || 'as the spec says'}`);
      return false;
    }
    return true;
  }

  number(value: Json, path: string, low?: number, high?: number): boolean {
    if (!isNumber(value)) {
      this.add(path, `should be a number, not ${what(value)}`);
      return false;
    }
    if ((low !== undefined && value < low) || (high !== undefined && value > high)) {
      const bounds =
        low !== undefined && high !== undefined
          ? `from ${num(low)} to ${num(high)}`
          : low !== undefined
            ? `at least ${num(low)}`
            : `at most ${num(high as number)}`;
      this.add(path, `${num(value)} should be ${bounds}`);
      return false;
    }
    return true;
  }

  integer(value: Json, path: string, low?: number, high?: number): boolean {
    if (!(isNumber(value) && Number.isInteger(value))) {
      this.add(path, `should be a whole number, not ${what(value)}`);
      return false;
    }
    return this.number(value, path, low, high);
  }
}

function span(check: Check, value: Json, path: string): boolean {
  if (!(Array.isArray(value) && value.length === 2)) {
    check.add(path, `should be [start, end] in seconds, not ${what(value)}`);
    return false;
  }
  const a = check.number(value[0], `${path}[0]`);
  const b = check.number(value[1], `${path}[1]`);
  if (!a || !b) return false;
  if ((value[0] as number) > (value[1] as number)) {
    check.add(path, `starts at ${num(value[0] as number)}, after it ends at ${num(value[1] as number)}`);
    return false;
  }
  return true;
}

function box(check: Check, value: Json, path: string): boolean {
  if (!(Array.isArray(value) && value.length === 4)) {
    check.add(path, `should be [x, y, w, h] in fractions of the picture, not ${what(value)}`);
    return false;
  }
  const fine = value.map((part, n) => check.number(part, `${path}[${n}]`, 0, 1));
  if (!fine.every(Boolean)) return false;
  const [x, y, w, h] = value as number[];
  if (w <= 0 || h <= 0) {
    check.add(path, 'has no width or no height');
    return false;
  }
  if (x + w > 1 + EDGE || y + h > 1 + EDGE) {
    check.add(path, 'reaches past the edge of the picture');
    return false;
  }
  return true;
}

function point(check: Check, value: Json, path: string): boolean {
  if (!(Array.isArray(value) && value.length === 2)) {
    check.add(path, `should be [x, y] in fractions of the picture, not ${what(value)}`);
    return false;
  }
  return value.map((part, n) => check.number(part, `${path}[${n}]`, 0, 1)).every(Boolean);
}

function where(check: Check, value: Json, path: string): void {
  if (!check.object(value, path)) return;
  const places = WHERE_PLACES.filter((name) => name in value);
  if (!places.length && !('face' in value)) check.add(path, 'should say one place: box, point, track, crop or face');
  else if (places.length > 1) check.add(path, `says more than one place (${places.join(', ')}); a note has one`);
  if ('box' in value) box(check, value.box, `${path}.box`);
  if ('point' in value) point(check, value.point, `${path}.point`);
  if ('track' in value) {
    const track = value.track;
    if (!(Array.isArray(track) && track.length)) {
      check.add(`${path}.track`, 'should be a list of {t, box}, at least one');
    } else {
      let last: number | undefined;
      track.forEach((key, n) => {
        const at = `${path}.track[${n}]`;
        if (!check.object(key, at)) return;
        if (!('t' in key) || !('box' in key)) {
          check.add(at, 'needs t and box');
          return;
        }
        if (check.number(key.t, `${at}.t`)) {
          if (last !== undefined && (key.t as number) < last) check.add(`${at}.t`, 'goes back in time; keys are in order');
          last = key.t as number;
        }
        box(check, key.box, `${at}.box`);
      });
    }
  }
  if ('face' in value) check.string(value.face, `${path}.face`);
  if ('crop' in value && check.object(value.crop, `${path}.crop`)) {
    const crop = value.crop as Obj;
    check.string(crop.aspect, `${path}.crop.aspect`, ASPECT, 'an aspect such as 9:16');
    box(check, crop.box, `${path}.crop.box`);
  }
  if ('camera' in value) check.string(value.camera, `${path}.camera`, HASH, 'a hash such as qh1:…');
}

function ids(check: Check, value: Json, path: string): string[] {
  if (!Array.isArray(value)) {
    check.add(path, `should be a list of note ids, not ${what(value)}`);
    return [];
  }
  value.forEach((one, n) => check.string(one, `${path}[${n}]`, ULID, 'a note id (a ULID)'));
  return value.filter((one): one is string => typeof one === 'string');
}

function valueRules(check: Check, raw: Obj, path: string): void {
  const kind = raw.kind;
  const value = 'value' in raw ? raw.value : {};
  if (!isObject(value)) return;
  const v = `${path}.value`;
  const need = (name: string): boolean => {
    if (!(name in value)) {
      check.add(v, `a ${kind} note needs value.${name}`);
      return false;
    }
    return true;
  };
  const needNote = (name: string): void => {
    if (!(name in raw)) check.add(path, `a ${kind} note needs ${name}`);
  };
  const who = Array.isArray(raw.who) ? raw.who : [];
  switch (kind) {
    case 'person':
      if (!who.length) check.add(path, 'a person note needs who');
      for (const name of ['seen', 'heard']) {
        if (name in value && typeof value[name] !== 'boolean') check.add(`${v}.${name}`, 'should be true or false');
      }
      break;
    case 'speaker':
      if (!who.length) check.add(path, 'a speaker note needs who');
      needNote('when');
      break;
    case 'object':
    case 'topic':
    case 'tag':
    case 'moment':
      if (need('label') && !(typeof value.label === 'string' && value.label)) {
        check.add(`${v}.label`, 'should be a word or a few');
      }
      if ('count' in value) check.integer(value.count, `${v}.count`, 0);
      break;
    case 'scene':
      if (!('label' in value) && !('place' in value)) check.add(v, 'a scene note needs value.label or value.place');
      break;
    case 'words':
      if (need('file')) check.string(value.file, `${v}.file`);
      break;
    case 'description':
      if (need('text')) check.string(value.text, `${v}.text`);
      break;
    case 'date':
      if (need('at')) check.string(value.at, `${v}.at`, PARTIAL_DATE, 'a date such as 1987, 1987-12 or 1987-12-25');
      break;
    case 'interest':
      if ('rank' in value) check.integer(value.rank, `${v}.rank`, 1);
      break;
    case 'look':
      if (!('where' in raw) && !who.length) check.add(path, 'a look note needs where or who');
      break;
    case 'crop':
      if (need('aspect')) check.string(value.aspect, `${v}.aspect`, ASPECT, 'an aspect such as 9:16');
      if (!(isObject(raw.where) && 'box' in raw.where)) check.add(path, 'a crop note needs where.box');
      break;
    case 'still':
      needNote('when');
      if ('use' in value) check.string(value.use, `${v}.use`);
      break;
    case 'camera':
      if (need('camera')) check.string(value.camera, `${v}.camera`, HASH, "a camera's hash such as qh1:…");
      break;
    case 'cut':
      needNote('when');
      if (need('at') && !['in', 'out', 'any'].includes(value.at as string)) {
        check.add(`${v}.at`, `should be in, out or any, not ${what(value.at)}`);
      }
      break;
    case 'avoid':
      if ('reason' in value) check.string(value.reason, `${v}.reason`);
      break;
    case 'quality':
      if (need('aspect')) check.string(value.aspect, `${v}.aspect`);
      if (need('level')) check.string(value.level, `${v}.level`);
      break;
    case 'filler':
      if ('word' in value) check.string(value.word, `${v}.word`);
      break;
    case 'verdict':
      if (need('value') && !['keep', 'maybe', 'kill'].includes(value.value as string)) {
        check.add(`${v}.value`, `should be keep, maybe or kill, not ${what(value.value)}`);
      }
      if ('stars' in value) check.integer(value.stars, `${v}.stars`, 1, 5);
      if ('reasons' in value && !(Array.isArray(value.reasons) && value.reasons.every((one) => typeof one === 'string'))) {
        check.add(`${v}.reasons`, 'should be a list of words');
      }
      break;
    case 'rating':
      if (need('stars')) check.integer(value.stars, `${v}.stars`, 1, 5);
      break;
    case 'comment':
      if (need('text') && !(typeof value.text === 'string' && /[^ \t\r\n]/.test(value.text))) {
        check.add(`${v}.text`, 'should be a few words');
      }
      break;
    case 'metadata':
      if (need('source') && !(typeof value.source === 'string' && value.source)) {
        check.add(`${v}.source`, 'should name where it was read from: exif, container, …');
      }
      if (need('fields') && !isObject(value.fields)) check.add(`${v}.fields`, 'should be an object of what was read');
      break;
    case 'pair':
      for (const name of ['better', 'worse']) {
        if (need(name)) check.string(value[name], `${v}.${name}`, HASH, "a cut's hash such as qh1:…");
      }
      if (value.better !== undefined && value.better === value.worse) check.add(v, 'better and worse are the same cut');
      break;
    case 'correction':
      if (need('what') && !(typeof value.what === 'string' && value.what)) {
        check.add(`${v}.what`, 'should name what was wrong: frame, camera, span, caption, …');
      }
      break;
    case 'posted':
      if (need('where')) check.string(value.where, `${v}.where`);
      break;
    case 'permission':
      if (!who.length) check.add(path, 'a permission note needs who');
      if (need('ok') && !(typeof value.ok === 'boolean' || value.ok === 'ask')) {
        check.add(`${v}.ok`, `should be true, false or "ask", not ${what(value.ok)}`);
      }
      if ('for' in value && !['public', 'private'].includes(value.for as string)) {
        check.add(`${v}.for`, `should be public or private, not ${what(value.for)}`);
      }
      break;
    case 'private':
      if (need('level') && !(typeof value.level === 'string' && value.level)) {
        check.add(`${v}.level`, 'should be house, no-ai, never-post or a level of your own');
      }
      break;
    case 'withdraw':
      if (!(Array.isArray(raw.withdraws) && raw.withdraws.length)) check.add(path, 'a withdraw note needs withdraws');
      break;
  }
}

function note(check: Check, raw: Json, path: string): Note | undefined {
  if (!check.object(raw, path)) return undefined;
  const before = check.problems.length;
  for (const name of ['id', 'at', 'by', 'kind']) {
    if (!(name in raw)) check.add(path, `needs ${name}`);
  }
  if ('id' in raw) check.string(raw.id, `${path}.id`, ULID, 'a ULID (26 letters and digits)');
  if ('at' in raw && check.string(raw.at, `${path}.at`, DATETIME, 'a time such as 2026-01-02T09:30:00Z')) {
    if (Number.isNaN(Date.parse(raw.at as string))) check.add(`${path}.at`, `'${raw.at}' is not a real time`);
  }
  if ('by' in raw) check.string(raw.by, `${path}.by`, BY, 'person:…, model:…, rule:…, engine:… or app:…');
  if ('for' in raw) check.string(raw.for, `${path}.for`, FOR, 'person:…');
  if ('kind' in raw) check.string(raw.kind, `${path}.kind`, KIND, 'a kind: lower case letters, digits and dashes');
  if ('when' in raw) span(check, raw.when, `${path}.when`);
  if ('where' in raw) where(check, raw.where, `${path}.where`);
  if ('who' in raw) {
    if (Array.isArray(raw.who)) {
      raw.who.forEach((one, n) => check.string(one, `${path}.who[${n}]`, PERSON, 'a person: persona:… or cluster:…'));
    } else {
      check.add(`${path}.who`, `should be a list of people, not ${what(raw.who)}`);
    }
  }
  if ('value' in raw) check.object(raw.value, `${path}.value`);
  if ('sign' in raw && !(raw.sign === 1 || raw.sign === -1)) {
    check.add(`${path}.sign`, `should be 1 or -1, not ${what(raw.sign)}`);
  }
  if ('sure' in raw) check.number(raw.sure, `${path}.sure`, 0, 1);
  if ('why' in raw) check.string(raw.why, `${path}.why`);
  if ('context' in raw) check.object(raw.context, `${path}.context`);
  if ('via' in raw && check.object(raw.via, `${path}.via`)) {
    const via = raw.via as Obj;
    for (const name of ['from', 'note']) if (!(name in via)) check.add(`${path}.via`, `needs ${name}`);
    if ('from' in via) check.string(via.from, `${path}.via.from`, HASH, 'the hash of the file it was copied from');
    if ('note' in via) check.string(via.note, `${path}.via.note`, ULID, 'a note id (a ULID)');
  }
  const replaces = 'replaces' in raw ? ids(check, raw.replaces, `${path}.replaces`) : [];
  const withdraws = 'withdraws' in raw ? ids(check, raw.withdraws, `${path}.withdraws`) : [];
  if (replaces.includes(raw.id as string) || withdraws.includes(raw.id as string)) {
    check.add(path, 'replaces or withdraws itself');
  }
  valueRules(check, raw, path);
  if (check.problems.length > before) return undefined;
  return raw as unknown as Note;
}

function subject(check: Check, value: Json, path: string): void {
  if (!check.object(value, path)) return;
  if (!('kind' in value)) check.add(path, 'needs kind: video, audio, photo, take, album or other');
  else check.string(value.kind, `${path}.kind`, KIND, 'a kind such as video, audio, photo, take or album');
  if (!['hash', 'dropbox_hash', 'name'].some((name) => name in value)) {
    check.add(path, 'needs hash, or dropbox_hash or name while the hash is not known');
  }
  if ('name' in value) check.string(value.name, `${path}.name`);
  if ('bytes' in value) check.integer(value.bytes, `${path}.bytes`, 0);
  if ('hash' in value) check.string(value.hash, `${path}.hash`, HASH, 'a hash such as qh1:…');
  for (const name of ['sha256', 'dropbox_hash']) {
    if (name in value) check.string(value[name], `${path}.${name}`, HEX64, '64 hexadecimal digits');
  }
  if ('seconds' in value) check.number(value.seconds, `${path}.seconds`, 0);
  if ('size' in value) {
    const size = value.size;
    if (!(Array.isArray(size) && size.length === 2)) check.add(`${path}.size`, 'should be [width, height] in pixels');
    else {
      check.integer(size[0], `${path}.size[0]`, 1);
      check.integer(size[1], `${path}.size[1]`, 1);
    }
  }
  if ('rate' in value && check.number(value.rate, `${path}.rate`) && (value.rate as number) <= 0) {
    check.add(`${path}.rate`, 'should be more than 0');
  }
  if ('taken' in value && check.object(value.taken, `${path}.taken`)) {
    const taken = value.taken as Obj;
    if (!('at' in taken)) check.add(`${path}.taken`, 'needs at');
    else check.string(taken.at, `${path}.taken.at`);
  }
  if ('first_seen' in value) {
    check.string(value.first_seen, `${path}.first_seen`, DATETIME, 'a time such as 2026-01-02T09:30:00Z');
  }
  if ('members' in value) {
    const members = value.members;
    if (!Array.isArray(members)) {
      check.add(`${path}.members`, 'should be a list');
      return;
    }
    members.forEach((member, n) => {
      const at = `${path}.members[${n}]`;
      if (!check.object(member, at)) return;
      if (!('hash' in member) && !('name' in member)) check.add(at, 'needs hash or name');
      if ('hash' in member) check.string(member.hash, `${at}.hash`, HASH, 'a hash such as qh1:…');
      if ('name' in member) check.string(member.name, `${at}.name`);
      if ('offset' in member) check.number(member.offset, `${at}.offset`);
      if ('person' in member) check.string(member.person, `${at}.person`, PERSON, 'a person: persona:…');
    });
  }
}

function origin(check: Check, value: Json, path: string): void {
  if (!check.object(value, path)) return;
  if (!('made_by' in value)) check.add(path, 'needs made_by: the command a person would run');
  else if (!(typeof value.made_by === 'string' && value.made_by)) {
    check.add(`${path}.made_by`, 'should be the command a person would run');
  }
  if ('at' in value) check.string(value.at, `${path}.at`, DATETIME, 'a time such as 2026-01-02T09:30:00Z');
  if ('recipe' in value) check.object(value.recipe, `${path}.recipe`);
  if (!('from' in value)) {
    check.add(path, 'needs from: what it was made from');
    return;
  }
  const sources = value.from;
  if (!Array.isArray(sources)) {
    check.add(`${path}.from`, 'should be a list');
    return;
  }
  sources.forEach((source, n) => {
    const at = `${path}.from[${n}]`;
    if (!check.object(source, at)) return;
    if (!('hash' in source) && !('name' in source)) check.add(at, 'needs hash or name');
    if ('hash' in source) check.string(source.hash, `${at}.hash`, HASH, 'a hash such as qh1:…');
    for (const name of ['name', 'path', 'role']) if (name in source) check.string(source[name], `${at}.${name}`);
    if ('spans' in source) {
      if (!Array.isArray(source.spans)) check.add(`${at}.spans`, 'should be a list of {src, out}');
      else {
        source.spans.forEach((one, m) => {
          const sp = `${at}.spans[${m}]`;
          if (!check.object(one, sp)) return;
          for (const name of ['src', 'out']) {
            if (!(name in one)) check.add(sp, `needs ${name}`);
            else span(check, one[name], `${sp}.${name}`);
          }
        });
      }
    }
    if ('frame' in source) {
      const frame = source.frame;
      if (Array.isArray(frame) && frame.length && isObject(frame[0])) {
        let last: number | undefined;
        frame.forEach((key, m) => {
          const kp = `${at}.frame[${m}]`;
          if (!check.object(key, kp)) return;
          if (!('out' in key) || !('box' in key)) {
            check.add(kp, 'needs out and box');
            return;
          }
          if (check.number(key.out, `${kp}.out`)) {
            if (last !== undefined && (key.out as number) < last) check.add(`${kp}.out`, 'goes back in time; keys are in order');
            last = key.out as number;
          }
          box(check, key.box, `${kp}.box`);
        });
      } else {
        box(check, frame, `${at}.frame`);
      }
    }
  });
}

/** A notes file from its JSON, checked. Throws a `NotesError` naming every problem and where it is. */
export function parse(data: Json, source?: string): NotesFile {
  const check = new Check();
  if (!check.object(data, '$')) throw new NotesError(check.problems, source);
  const spec = data.spec;
  if (spec !== SPEC) {
    if (typeof spec === 'string' && spec.startsWith('media-notes/')) {
      check.add('$.spec', `'${spec}' is a version this reader does not know; it reads ${SPEC}`);
    } else {
      check.add('$.spec', `should be '${SPEC}'` + (spec === undefined ? '' : `, not ${what(spec)}`));
    }
    throw new NotesError(check.problems, source);
  }
  if (!('subject' in data)) check.add('$', 'needs subject');
  else subject(check, data.subject, '$.subject');
  if ('origin' in data) origin(check, data.origin, '$.origin');
  if ('people' in data && check.object(data.people, '$.people')) {
    for (const [key, name] of Object.entries(data.people as Obj)) {
      if (!PERSON.test(key)) check.add(`$.people['${key}']`, 'should be keyed by persona:… or cluster:…');
      else if (typeof name !== 'string') check.add(`$.people['${key}']`, `should be a name, not ${what(name)}`);
    }
  }
  if (!('notes' in data)) check.add('$', 'needs notes (a list, empty at first)');
  else if (!Array.isArray(data.notes)) check.add('$.notes', 'should be a list');
  else {
    const seen = new Map<string, number>();
    data.notes.forEach((raw, n) => {
      const one = note(check, raw, `$.notes[${n}]`);
      if (!one) return;
      if (seen.has(one.id)) {
        check.add(`$.notes[${n}].id`, `${one.id} is used already, by $.notes[${seen.get(one.id)}]`);
        return;
      }
      seen.set(one.id, n);
    });
  }
  if (check.problems.length) throw new NotesError(check.problems, source);
  return data as unknown as NotesFile;
}

/** One note on its own, checked as it would be in a file. */
export function checkNote(raw: Json): Note {
  const check = new Check();
  const one = note(check, raw, '$');
  if (check.problems.length || !one) throw new NotesError(check.problems);
  return one;
}

/** What is allowed and still worth saying: a kind nobody defined. */
export function warnings(file: NotesFile): string[] {
  const said: string[] = [];
  file.notes.forEach((one, n) => {
    if (!(CORE_KINDS as readonly string[]).includes(one.kind) && !one.kind.startsWith('x-')) {
      said.push(`$.notes[${n}].kind: '${one.kind}' is not a core kind; one of your own is written x-OWNER-NAME`);
    }
  });
  return said;
}
