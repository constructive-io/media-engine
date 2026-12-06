import { beside, clock, conflictedOriginal, idTime, inStore, isNotesFile, newId, parse, span, ULID, warnings } from '../src';

describe('ids', () => {
  it('are ULIDs, unique, and sort in the order made', () => {
    const made = Array.from({ length: 2000 }, () => newId());
    expect(new Set(made).size).toBe(made.length);
    expect([...made].sort()).toEqual(made);
    for (const one of made.slice(0, 20)) expect(one).toMatch(ULID);
    expect(Math.abs(idTime(made[0]) - Date.now())).toBeLessThan(5000);
    expect(idTime(newId(1_700_000_000_000))).toBe(1_700_000_000_000);
  });
});

describe('times', () => {
  it('are read as people write them', () => {
    expect(span('1:00-2:10')).toEqual([60, 130]);
    expect(span('1:02:03.5')).toEqual([3723.5, 3723.5]);
    expect(() => span('later')).toThrow(/not a time/);
    expect(clock(3723.5)).toBe('1:02:03.5');
    expect(clock(59.96)).toBe('1:00.0');
  });
});

describe('paths', () => {
  it('name the notes file beside a file, in the store, and the original of a conflicted copy', () => {
    expect(beside('clips/talk.mp4')).toBe('clips/talk.mp4.media-notes.json');
    expect(inStore('qh1:9f2c41', '/srv/media')).toBe('/srv/media/notes/9f/qh1-9f2c41.media-notes.json');
    for (const name of [
      "clips/talk.mp4.media-notes (Ada's conflicted copy 2026-01-02).json",
      "clips/talk.mp4 (Ada's conflicted copy 2026-01-02).media-notes.json"
    ]) {
      expect(conflictedOriginal(name)).toBe('clips/talk.mp4.media-notes.json');
      expect(isNotesFile(name)).toBe(false);
    }
    expect(conflictedOriginal('talk (final).mp4.media-notes.json')).toBeUndefined();
  });
});

describe('warnings', () => {
  it('name a kind nobody defined', () => {
    const file = parse({
      spec: 'media-notes/1',
      subject: { kind: 'photo', name: 'a.jpg' },
      notes: [{ id: newId(), at: '2026-01-02T09:00:00Z', by: 'person:ada', kind: 'sparkle' }]
    });
    expect(warnings(file)[0]).toMatch(/not a core kind/);
  });
});
