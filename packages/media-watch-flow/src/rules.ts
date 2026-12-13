import type { PlaceConfig, RuleConfig } from './config';
import { minuteOfDay } from './time';

/** What the cheap look found in one item, in the terms the rules speak. */
export interface Facts {
  camera: string;
  at: number;
  person: boolean;
  personScore: number;
  people: number;
  faces: number;
  clearFaces: number;
  largestFacePx: number;
  named: string[];
  suggested: { name: string; likeness: number }[];
  unknownClearFaces: number;
  durationS?: number;
  bestSighting?: string;
}

export interface Decision { decision: string; reason: string; matched: string[] }

export interface RuleHelpers {
  /** How many earlier items on these cameras within the window look like this one's best person. */
  returns(rule: RuleConfig, facts: Facts): Promise<number>;
}

/** Facts from `media watch probe` output for an item's stills. */
export function factsOf(place: PlaceConfig, camera: string, at: number, probe: any, durationS?: number): Facts {
  const stills = probe?.stills ?? [];
  const minScore = place.triage.person_min_score;
  const people = stills.flatMap((s: any) => s.people ?? []);
  const faces = stills.flatMap((s: any) => s.faces ?? []);
  const sure = people.filter((p: any) => (p.score ?? 0) >= minScore);
  const clear = faces.filter((f: any) => f.clear && (f.pixels ?? 0) >= place.triage.clear_face_px);
  const best = sure.slice().sort((a: any, b: any) => b.box[2] * b.box[3] - a.box[2] * a.box[3])[0];
  return {
    camera,
    at,
    person: sure.length > 0,
    personScore: Math.max(0, ...people.map((p: any) => p.score ?? 0)),
    people: Math.max(0, ...stills.map((s: any) => (s.people ?? []).filter((p: any) => (p.score ?? 0) >= minScore).length)),
    faces: faces.length,
    clearFaces: clear.length,
    largestFacePx: Math.max(0, ...faces.map((f: any) => f.pixels ?? 0)),
    named: [...new Set<string>(faces.map((f: any) => f.named).filter(Boolean))],
    suggested: faces.filter((f: any) => f.suggested).map((f: any) => ({ name: f.suggested, likeness: f.likeness ?? 0 })),
    unknownClearFaces: clear.filter((f: any) => !f.named && !f.suggested).length,
    durationS,
    bestSighting: best?.sighting
  };
}

export function inWindow(minute: number, from: string, to: string): boolean {
  const m = (t: string) => { const [h, mm] = t.split(':').map(Number); return h * 60 + mm; };
  const a = m(from), b = m(to);
  return a <= b ? minute >= a && minute < b : minute >= a || minute < b;
}

/** Does one rule match? Returns why, or null. */
export async function matches(place: PlaceConfig, rule: RuleConfig, f: Facts, helpers: RuleHelpers): Promise<string | null> {
  if (rule.enabled === false || !f.person) return null;
  if (rule.cameras && rule.kind !== 'returns' && !rule.cameras.includes(f.camera)) return null;
  switch (rule.kind) {
  case 'flagged': {
    const people: string[] = rule.people ?? [];
    const least = rule.least_likeness ?? 0.5;
    const hit = f.named.find(n => people.includes(n)) ?? f.suggested.find(s => people.includes(s.name) && s.likeness >= least)?.name;
    return hit ? `matches flagged person ${hit}` : null;
  }
  case 'quiet_hours':
    return inWindow(minuteOfDay(f.at, place.timezone), rule.from, rule.to) ? `person during quiet hours ${rule.from}-${rule.to}` : null;
  case 'linger': {
    const limit = typeof rule.seconds === 'number' ? rule.seconds : rule.seconds?.[f.camera];
    return limit && f.durationS != null && f.durationS >= limit ? `on ${f.camera} for ${Math.round(f.durationS)} s (limit ${limit} s)` : null;
  }
  case 'returns': {
    if (rule.cameras && !rule.cameras.includes(f.camera)) return null;
    const before = await helpers.returns(rule, f);
    return before + 1 >= (rule.times ?? 3) ? `seen ${before + 1} times within ${rule.within_minutes ?? 60} min` : null;
  }
  case 'unknown_face': {
    const px = rule.min_px ?? place.triage.clear_face_px;
    return f.unknownClearFaces > 0 && f.largestFacePx >= px ? `clear face (${f.largestFacePx} px) nobody has named` : null;
  }
  default:
    throw new Error(`unknown rule kind "${(rule as RuleConfig).kind}" in ${rule.name}`);
  }
}

/** discard, or escalate:<graph> for the first rule that matches; every match goes in the reason. */
export async function decide(place: PlaceConfig, f: Facts, helpers: RuleHelpers): Promise<Decision> {
  if (!f.person) {
    return { decision: 'discard', reason: `no person confirmed by the engine (best score ${f.personScore.toFixed(2)}, needs ${place.triage.person_min_score})`, matched: [] };
  }
  const matched: { rule: RuleConfig; why: string }[] = [];
  for (const rule of place.triage.rules) {
    const why = await matches(place, rule, f, helpers);
    if (why) matched.push({ rule, why });
  }
  if (!matched.length) {
    const named = f.named.length ? `, named ${f.named.join(', ')}` : '';
    return { decision: 'discard', reason: `routine: ${f.people} person(s), ${f.clearFaces} clear face(s)${named}; no rule matched`, matched: [] };
  }
  return { decision: `escalate:${matched[0].rule.escalate}`, reason: matched.map(m => `${m.rule.name}: ${m.why}`).join('; '), matched: matched.map(m => m.rule.name) };
}
