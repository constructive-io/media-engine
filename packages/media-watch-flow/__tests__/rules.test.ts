import type { PlaceConfig } from '../src/config';
import { decide, factsOf, inWindow } from '../src/rules';

const place = {
  timezone: 'America/Los_Angeles',
  triage: {
    person_min_score: 0.5,
    clear_face_px: 80,
    rules: [
      { name: 'flagged-person', kind: 'flagged', people: ['Visitor 7'], escalate: 'incident' },
      { name: 'quiet-hours', kind: 'quiet_hours', from: '00:00', to: '05:00', cameras: ['lobby'], escalate: 'neighbor-cameras' },
      { name: 'linger', kind: 'linger', seconds: { 'front-door': 300 }, escalate: 'dense-clip' },
      { name: 'repeat-visit', kind: 'returns', cameras: ['front-door'], times: 3, within_minutes: 60, escalate: 'neighbor-cameras' },
      { name: 'unknown-clear-face', kind: 'unknown_face', enabled: false, escalate: 'dense-clip' }
    ]
  }
} as unknown as PlaceConfig;

const probe = (people: any[], faces: any[] = []) => ({ stills: [{ people, faces }] });
const person = { sighting: 's1', box: [0.1, 0.1, 0.2, 0.5], score: 0.9 };
const none = { returns: async () => 0 };
// 2026-12-12 16:00 PST and 02:30 PST
const DAY = Date.parse('2026-12-13T00:00:00Z') / 1000;
const NIGHT = Date.parse('2026-12-12T10:30:00Z') / 1000;

describe('triage rules', () => {
  it('discards a still the engine finds no person in', async () => {
    const f = factsOf(place, 'lobby', NIGHT, probe([{ ...person, score: 0.3 }]));
    expect((await decide(place, f, none)).decision).toBe('discard');
  });
  it('discards a routine daytime person', async () => {
    const d = await decide(place, factsOf(place, 'lobby', DAY, probe([person])), none);
    expect(d.decision).toBe('discard');
    expect(d.reason).toMatch(/no rule matched/);
  });
  it('escalates a person in the lobby during quiet hours to neighbor-cameras', async () => {
    const d = await decide(place, factsOf(place, 'lobby', NIGHT, probe([person])), none);
    expect(d.decision).toBe('escalate:neighbor-cameras');
  });
  it('escalates a long stay to dense-clip', async () => {
    const d = await decide(place, factsOf(place, 'front-door', DAY, probe([person]), 400), none);
    expect(d.decision).toBe('escalate:dense-clip');
  });
  it('escalates a third visit within the hour', async () => {
    const d = await decide(place, factsOf(place, 'front-door', DAY, probe([person])), { returns: async () => 2 });
    expect(d.decision).toBe('escalate:neighbor-cameras');
  });
  it('a flagged person outranks the other rules, and every match is in the reason', async () => {
    const f = factsOf(place, 'lobby', NIGHT, probe([person], [{ named: 'Visitor 7', pixels: 90, clear: true }]));
    const d = await decide(place, f, none);
    expect(d.decision).toBe('escalate:incident');
    expect(d.matched).toEqual(['flagged-person', 'quiet-hours']);
  });
  it('a disabled rule never matches', async () => {
    const f = factsOf(place, 'garage-west', DAY, probe([person], [{ pixels: 120, clear: true }]));
    expect((await decide(place, f, none)).decision).toBe('discard');
  });
  it('quiet hours may cross midnight', () => {
    expect(inWindow(23 * 60 + 30, '22:00', '05:00')).toBe(true);
    expect(inWindow(12 * 60, '22:00', '05:00')).toBe(false);
  });
});
