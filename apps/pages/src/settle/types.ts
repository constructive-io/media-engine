/** Where a disagreement is in its crop: left, top, width and height, as shares of the crop under its label. */
export type Box = [number, number, number, number];

/** One place where the main and the second reader read a page differently, and what a person made of it. */
export type Item = {
  n: number;
  page: number;
  main: string;
  second: string;
  /** The main reader's words either side of it. */
  before: string;
  after: string;
  why: string;
  /** The witnesses that read what the main reader read, and those that read what the second did. */
  for_main: string[];
  for_second: string[];
  crop: boolean;
  box: Box | null;
  /** Settled before the document was last read: no crop was drawn of it. */
  earlier: boolean;
  chosen: string | null;
  by: string;
  at: string;
  /** Whether what was chosen stands in the text; false when its place was not found. */
  placed: boolean | null;
};

export type Listing = {
  /** The document the choices are put into, and what it was read from. */
  name: string;
  source: string;
  /** The readers, the main one first. */
  readers: string[];
  pages: number;
  read: number;
  /** Whose name the page starts with, when the engine knows one. */
  by: string;
  /** Changes when the document is read again: what the page asks carries it. */
  made: string;
  /** How tall the label drawn above each crop is, in the crop's pixels. */
  label: number;
  items: Item[];
};

export type Choice = { ok: true; placed: boolean; item: Item };

/** Which reading a choice is: one reader's, or the person's own words. */
export const kindOf = (item: Item): 'main' | 'second' | 'own' | null =>
  item.chosen == null ? null : item.chosen === item.main ? 'main' : item.chosen === item.second ? 'second' : 'own';

export const count = (n: number, thing: string): string => `${n.toLocaleString()} ${thing}${n === 1 ? '' : 's'}`;

/** Two readings apart: what each starts with and ends with alike, and the middle where they differ. */
export function apart(one: string, other: string): [string, string, string] {
  if (!one || !other) return ['', one, ''];
  let head = 0;
  while (head < one.length && head < other.length && one[head] === other[head]) head += 1;
  let tail = 0;
  while (tail < one.length - head && tail < other.length - head && one[one.length - 1 - tail] === other[other.length - 1 - tail]) tail += 1;
  if (head + tail === 0) return ['', one, ''];
  // All of it is in the other, which has more: nothing of this one is the difference.
  if (head + tail >= one.length) return [one.slice(0, head), '', one.slice(head)];
  return [one.slice(0, head), one.slice(head, one.length - tail), one.slice(one.length - tail)];
}
