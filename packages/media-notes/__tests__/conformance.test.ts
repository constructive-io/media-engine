import { readdirSync, readFileSync } from 'fs';
import { join } from 'path';

import { checkNote, flowBack, memberNotes, Note, NotesError, parse, view, viewJson } from '../src';

// The same files the engine's Python is tested on.
const FIXTURES = join(__dirname, '..', '..', '..', 'tests', 'fixtures', 'media-notes');

const files = (folder: string): [string, any][] =>
  readdirSync(join(FIXTURES, folder))
    .filter((name) => name.endsWith('.json'))
    .sort()
    .map((name) => [name, JSON.parse(readFileSync(join(FIXTURES, folder, name), 'utf8'))]);

function same(a: unknown, b: unknown): boolean {
  if (typeof a === 'number' && typeof b === 'number') return Math.abs(a - b) < 1e-6;
  if (Array.isArray(a) && Array.isArray(b)) return a.length === b.length && a.every((one, n) => same(one, b[n]));
  if (a && b && typeof a === 'object' && typeof b === 'object') {
    const ka = Object.keys(a as object).sort();
    const kb = Object.keys(b as object).sort();
    return same(ka, kb) && ka.every((key) => same((a as any)[key], (b as any)[key]));
  }
  return a === b;
}

const counter = (): (() => string) => {
  let n = 0;
  return () => `01JF${String(++n).padStart(22, '0')}`;
};

describe('valid files', () => {
  it.each(files('valid'))('%s parses', (_, data) => {
    expect(() => parse(data)).not.toThrow();
  });
});

describe('invalid files', () => {
  it.each(files('invalid'))('%s is refused where it is wrong', (_, testCase) => {
    let caught: NotesError | undefined;
    try {
      parse(testCase.file);
    } catch (error) {
      caught = error as NotesError;
    }
    expect(caught).toBeInstanceOf(NotesError);
    const at = (caught as NotesError).problems.map((problem) => problem.split(': ')[0]);
    for (const wanted of testCase.paths) expect(at).toContain(wanted);
  });
});

describe('the current view', () => {
  it.each(files('view'))('%s', (_, testCase) => {
    const log = testCase.notes.map((one: unknown) => checkNote(one));
    const got = viewJson(view(log, { when: testCase.when, kinds: testCase.kinds }));
    if (!same(got, testCase.expect)) expect(got).toEqual(testCase.expect);
  });
});

describe('notes flow back', () => {
  it.each(files('flow'))('%s', (_, testCase) => {
    const held: Record<string, Note[]> = {};
    for (const [hash, notes] of Object.entries(testCase.held as Record<string, unknown[]>)) {
      held[hash] = notes.map((one) => checkNote(one));
    }
    const got = flowBack(testCase.note, parse(testCase.output), { held, newId: counter() });
    if (!same(got, testCase.expect)) expect(got).toEqual(testCase.expect);
    for (const one of got) for (const note of one.notes) expect(() => checkNote(note)).not.toThrow();
  });
});

describe('groups', () => {
  it.each(files('groups'))('%s', (_, testCase) => {
    const group = parse(testCase.group);
    for (const member of group.subject.members ?? []) {
      const got = memberNotes(group, member).map((note) => ({
        id: note.id,
        when: note.when,
        ...(note.where ? { where: note.where } : {})
      }));
      if (!same(got, testCase.expect[member.hash as string])) expect(got).toEqual(testCase.expect[member.hash as string]);
    }
  });
});
