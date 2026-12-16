// What the engine tells the page of a folder (`notes/viewer.py`), and what the page keeps of it.

export type Flag = 'pick' | 'reject' | null;
export type Kind = 'photo' | 'video' | 'audio' | 'other';

/** What is said of the whole of a file: enough for a thumbnail and to filter by. */
export type Whole = { stars: number; flag: Flag; tags: string[]; comments: number; stretches: number };

/** A file of the folder as it is listed. `i` is its number in this listing, and changes when files move. */
export type FileRow = Partial<Whole> & {
  i: number;
  name: string;
  kind: Kind;
  floor: boolean;
  /** How the page shows it: as it is, as a JPEG made from it, or in a player. */
  shown: 'image' | 'preview' | 'video' | 'audio';
  /** When it was last changed, in seconds. */
  at: number;
  broken?: string;
};

export type Listing = {
  folder: string;
  by: string;
  files: FileRow[];
  /** The name of this listing: a thumbnail asked for with it is never one of another listing's file. */
  made: string;
  floor: string | null;
  /** Whether the machine has a folder dialog the engine can open. */
  chooser: boolean;
  /** What the file manager is called here. */
  manager: string;
};

/** A stretch of a recording, in its own seconds; an end that is null is open. */
export type Span = [number | null, number | null];

export type Note = {
  id: string;
  kind: string;
  by: string;
  at: string;
  value: { stars?: number; label?: string; text?: string; reason?: string; level?: string; value?: string; source?: string } & Record<string, unknown>;
  sign: number | null;
  why: string | null;
  /** Where it stands: null for the whole file. */
  spans: (Span | null)[];
  who: string[];
  box?: [number, number, number, number];
  point?: [number, number];
};

export type Detail = Whole & {
  i: number;
  name: string;
  kind: Kind;
  floor: boolean;
  shown: 'image' | 'preview' | 'video' | 'audio';
  path: string;
  notes: Note[];
  metadata: Record<string, Record<string, unknown>>;
};

/** A file by something that stays the same when the list is made again: where it is, and its name. */
export const keyOf = (file: { name: string; floor: boolean }): string => (file.floor ? `floor:${file.name}` : file.name);

export const base = (name: string): string => name.slice(name.lastIndexOf('/') + 1);

export type Filters = {
  place: 'folder' | 'floor' | 'all';
  kind: '' | 'photo' | 'video' | 'audio';
  /** '0' is no stars; a number is that many or more. */
  stars: '' | '0' | '1' | '2' | '3' | '4' | '5';
  flag: '' | 'pick' | 'keep' | 'reject' | 'none';
  /** `todo`: neither stars nor an answer yet. `done`: one or the other. */
  rated: '' | 'todo' | 'done';
  text: string;
};

export const NO_FILTERS: Filters = { place: 'folder', kind: '', stars: '', flag: '', rated: '', text: '' };

export type Sort = 'name' | 'date' | 'stars' | 'kind';

export const rated = (file: FileRow): boolean => !!(file.stars || file.flag);

export function passes(file: FileRow, filters: Filters): boolean {
  const { place, kind, stars, flag, text } = filters;
  if (place !== 'all' && file.floor !== (place === 'floor')) return false;
  if (kind && file.kind !== kind) return false;
  if (stars === '0' ? file.stars : stars && (file.stars || 0) < Number(stars)) return false;
  if (flag === 'pick' && file.flag !== 'pick') return false;
  if (flag === 'reject' && file.flag !== 'reject') return false;
  if (flag === 'keep' && file.flag === 'reject') return false;
  if (flag === 'none' && file.flag) return false;
  if (filters.rated === 'todo' && rated(file)) return false;
  if (filters.rated === 'done' && !rated(file)) return false;
  const word = text.trim().toLowerCase();
  if (word && !(file.name.toLowerCase().includes(word) || (file.tags || []).some((tag) => tag.toLowerCase().includes(word)))) return false;
  return true;
}

const KIND_ORDER: Record<string, number> = { photo: 0, video: 1, audio: 2, other: 3 };

export function sorted(files: FileRow[], sort: Sort): FileRow[] {
  if (sort === 'name') return files;
  const by: Record<Exclude<Sort, 'name'>, (a: FileRow, b: FileRow) => number> = {
    date: (a, b) => b.at - a.at,
    stars: (a, b) => (b.stars || 0) - (a.stars || 0) || Number(b.flag === 'pick') - Number(a.flag === 'pick') || Number(a.flag === 'reject') - Number(b.flag === 'reject'),
    kind: (a, b) => KIND_ORDER[a.kind] - KIND_ORDER[b.kind],
  };
  return [...files].sort((a, b) => by[sort](a, b) || a.i - b.i);
}

export const count = (n: number, one: string, many = `${one}s`): string => `${n.toLocaleString()} ${n === 1 ? one : many}`;

// What the engine answers to the things that copy and move files. Asked with `dry`, nothing has happened.

export type Swept = {
  dry: boolean;
  floor: string;
  out: number;
  back: number;
  going: { name: string; to: string; why: string }[];
  coming: { name: string; to: string; why: string }[];
  left: string[];
  /** What could not be written in a file's notes, though the files moved. */
  notes: string[];
  undo: string | null;
};

export type Shared = {
  dry: boolean;
  to: string;
  exists: boolean;
  chosen: number;
  copied: string[];
  same: number;
  stale: string[];
  pruned: string[];
  left: string[];
  unrated: number;
};

export type Moved = { dry: boolean; to: string; exists: boolean; moved: { name: string; to: string }[]; left: string[]; undo: string | null };

export type Where = { path: string | null; exists: boolean; refused: string | null; holds?: number; under?: string };

/** Something the page can be asked to do to files on disk: each opens a card that says what will happen. */
export type Action =
  | { kind: 'copy'; what: 'picks' | 'stars' | 'selection'; files: FileRow[] }
  | { kind: 'move'; files: FileRow[] }
  | { kind: 'floor'; files: FileRow[] | null }
  | { kind: 'back'; files: FileRow[] | null };
