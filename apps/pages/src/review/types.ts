// What the engine says of a run's review (`shorts/review.py`), as the page reads it.

export type Verdict = 'keep' | 'maybe' | 'kill';
export type Chose = 'a' | 'b' | 'same';
/** What is gone through: a sample of the cuts not judged, all of them, pairs, or what was judged already. */
export type Mode = 'sample' | 'all' | 'pairs' | 'judged';
/** What can be said to be wrong at a moment of a cut. */
export type Fix = 'frame' | 'camera' | 'start' | 'end' | 'sound' | 'look' | 'away';

/** Something said to be wrong with a cut, standing: the note it is, and the moment it was said at. */
export type Correction = { id: string; what: Fix; said: string; t: number | null; at: string | null; point: [number, number] | null; should: string | null };

export type Said = { verdict: Verdict; stars: number | null; reason: string | null; note: string | null; at?: string | null };
export type PairSaid = { chose: Chose | null; reason: string | null; note: string | null; at?: string | null };

export type Cut = {
  id: string;
  rank: number;
  score: number | null;
  title: string;
  source: string;
  kind: string;
  seconds: number | null;
  aspect: string;
  look: string;
  /** The stretches of the recording it is cut from, in words. */
  where: string;
  reasons: string[];
  checks: string[];
  notes: string[];
  /** Its script, as the run wrote it down, and where it is now when it is there. */
  conv: string;
  script: string | null;
  held: boolean;
  sample: string | null;
  lines: { who: string; text: string }[];
  people: string[];
  video: string | null;
  sheet: string | null;
  corrections: Correction[];
  said: Said | null;
};

export type Pair = { a: Cut; b: Cut; said: PairSaid | null };
export type Item = Cut | Pair;

export type Review = {
  run: string;
  mode: Mode;
  /** The way the command asked for. */
  asked: Mode;
  items: Item[];
  chips: string[];
  /** The run has reasons of its own (its chips.txt), not the usual ones. */
  chips_own: boolean;
  usual: string[];
  cuts: number;
  judged: number;
  left: number;
  pairs_judged: number;
  count: number;
  by: string;
  top: number;
  /** The page is open on the machine the review runs on: the cut editor can be opened. */
  here: boolean;
};

type Rate = { judged: number; keep: number; maybe: number; kill: number; rate: number | null };
export type Group = Rate & { name: string };
export type Report = Rate & {
  cuts: number;
  top: Rate & { of: number };
  samples: Group[];
  sources: Group[];
  aspects: Group[];
  looks: Group[];
  reasons: [string, number][];
  stars: number | null;
  score: { keep: number | null; kill: number | null };
  pairs: { judged: number; same: number; higher_score_won: number; of: number };
};

/** What is held for a cut before it is answered: stars, one reason, a note. */
export type Draft = { stars: number | null; reason: string | null; note: string };

export const isPair = (item: Item | undefined | null): item is Pair => !!item && 'a' in item;

export const MODES: Record<Mode, { name: string; about: string }> = {
  sample: { name: 'A sample', about: 'Half from the top of the score, a quarter where it is least sure, a quarter at random' },
  all: { name: 'Every cut not judged', about: 'All of them, best score first' },
  pairs: { name: 'Pairs', about: 'Two cuts of one recording, side by side: which one?' },
  judged: { name: 'What was judged', about: 'The last answered first, to look again or answer again' },
};

export const VERDICTS: Record<Verdict, { name: string; done: string; key: string }> = {
  keep: { name: 'Keep', done: 'Kept', key: 'K' },
  maybe: { name: 'Maybe', done: 'Maybe', key: 'M' },
  kill: { name: 'Kill', done: 'Killed', key: 'X' },
};

/** The shape a cut is, as a number: `9:16` is 0.5625. */
export function shape(aspect: string): number {
  const found = /^(\d+(?:\.\d+)?):(\d+(?:\.\d+)?)$/.exec(aspect);
  const told = found ? Number(found[1]) / Number(found[2]) : NaN;
  return Number.isFinite(told) && told > 0 ? told : 9 / 16;
}

/** A persona as a person reads it: `persona:ada` is `ada`. */
export const person = (name: string): string => name.replace(/^persona:/, '');

export const plural = (n: number, one: string, many = `${one}s`): string => `${n.toLocaleString()} ${n === 1 ? one : many}`;
