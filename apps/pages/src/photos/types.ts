// What the engine tells the page of a collection of photographs (`photos/serve.py`), and what the page keeps of it.

/** Something that takes long, done by the engine away from the page: what it has said so far, and how it ended. */
export type Job = {
  id: number;
  what: 'add' | 'faces' | 'alike';
  title: string;
  running: boolean;
  lines: string[];
  error: string | null;
  result: Record<string, number> | null;
};

/** How far the collection is towards being sorted. */
export type SortCounts = { photos: number; sorted: number; unsorted: number; done: number; ready: number; facesLeft: number; undated: number; duplicates: number };

export type Summary = {
  photos: number;
  undated: number;
  faces: number;
  named: number;
  suggested: number;
  groups: number;
  /** Photographs no face model has looked at yet. */
  unlooked: number;
  unsorted: number;
  /** Photographs in a set of look-alikes nobody has settled. */
  alike: number;
  alikeSets: number;
  /** [year, how many]; a year that is null is the undated. */
  years: [number | null, number][];
  sorting: SortCounts;
  /** What the file manager is called here. */
  manager: string;
  /** Whether the machine has a folder dialog the engine can open. */
  chooser: boolean;
  /** Whether there is a trash the engine can move files to. */
  trash: boolean;
  job: Job | null;
};

/** A photograph as it is listed: enough for a thumbnail and its marks. */
export type Row = {
  id: string;
  name: string;
  folder: string;
  width: number | null;
  height: number | null;
  date: string | null;
  /** Where the date came from: `camera`, `filename`, `folder`, `file` (a guess) or `person`. */
  source: string | null;
  faces: number;
  /** Clear faces nobody has named or set aside. */
  unnamed: number;
  people: string[];
  done: boolean;
  sorted: boolean;
};

/** A face in a photograph: its box in shares of the picture, and whose it is, or is offered to be. */
export type Face = {
  id: string;
  x: number;
  y: number;
  w: number;
  h: number;
  clear: boolean;
  ignored: boolean;
  person: string | null;
  name: string | null;
  suggested: string | null;
  suggestedName: string | null;
  likeness: number | null;
  group: number | null;
};

export type Photo = {
  id: string;
  name: string;
  path: string;
  width: number | null;
  height: number | null;
  camera: string | null;
  date: string | null;
  source: string | null;
  faces: Face[];
  photoId: string | null;
  done: boolean;
  sorted: boolean;
  /** The name sorting gives it now. */
  willBe: string | null;
};

/** Somebody a face can be named: everyone on record, those with faces first. */
export type Name = { id: string; name: string; faces: number };

export type Person = { id: string; slug: string; name: string; faces: number; suggested: number; faceId: string | null; short: string | null; defaultShort: string };

export type Group = { number: number; faces: number; like: string | null; faceIds: string[] };

/** A face of somebody's, or one offered to be theirs. */
export type FaceOf = { id: string; photo: string; likeness: number | null; suggested: string | null; suggestedName: string | null };

export type SortKind = 'ready' | 'done' | 'facesLeft' | 'undated';
export type SortRow = { id: string; path: string; name: string; willBe: string; dated: boolean };
export type SortState = SortCounts & { list: SortRow[] };

export type Copy = { id: string; path: string; name: string; width: number; height: number; bytes: number; date: string | null; named: number; sorted: boolean; reasons: string[] };
export type AlikeSet = { number: number; best: string; sure: boolean; differ: boolean; copies: Copy[] };

export type Batch = { batch: string; mode: string; files: number; doneAt: string; undone: boolean; left: number; from: string; to: string };

/** What is at a path, before anything is done with it. */
export type Where = { path: string | null; exists: boolean; refused: string | null; holds?: number };

/** What sorting answers. */
export type Sorted = { batch: string; sorted: number; aside: number; renamed: number; failed: [string, string][]; done?: number };
export type SortPlan = { sort: number; aside: number; into: string; steps: { from: string; to: string; mode: string }[] };
export type OrganizePlan = { count: number; moves: { from: string; to: string; name: string; target: string }[] };
export type Kept = { sets: number; dropped: number; files: number; names: number; failed: [string, string][]; batch: string | null };
export type Emptied = { batch: string; trashed: number; kept: [string, string][]; keptCount: number };
export type Undone = { batch: string; undone: number; failed: [string, string][] };

export type Filters = {
  who: string;
  year: string;
  undated: boolean;
  unnamed: boolean;
  unsorted: boolean;
  folder: string;
};
export const NO_FILTERS: Filters = { who: '', year: '', undated: false, unnamed: false, unsorted: false, folder: '' };

/** Something the page can be asked to do that moves, copies or writes files, or says a lot at once: each opens
 * a card that says what will happen, and nothing happens before it is confirmed. */
export type Action =
  | { kind: 'sort'; photos: string[] | null; /** Done pressed with sorting at once on: the card may be told not to ask again. */ first?: boolean; /** Called once it is sorted. */ then?: () => void }
  | { kind: 'ready' }
  | { kind: 'organize'; rename: boolean }
  | { kind: 'keep'; set: AlikeSet; keeper: string }
  | { kind: 'keep-sure'; sets: AlikeSet[] }
  | { kind: 'empty' }
  | { kind: 'export' }
  | { kind: 'import' }
  | { kind: 'history' }
  | { kind: 'add' }
  | { kind: 'folders' }
  | { kind: 'undo'; batch: Batch | null }
  | { kind: 'yes-all'; faces: FaceOf[]; who: string | null };

export const size = (bytes: number): string => (bytes > 1e6 ? `${(bytes / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1e3))} KB`);

/** A date the engine only guessed at: from the file itself, or from the folder it is in. */
export const guessed = (row: { date: string | null; source: string | null }): boolean => !row.date || row.source === 'file' || row.source === 'folder';

export const SOURCES: Record<string, string> = { camera: 'from the camera', filename: 'from the file name', folder: 'from the folder', file: 'the file’s own date, a guess', person: 'given by a person' };

export const thumb = (id: string, large = false): string => `/thumb/${id}?s=${large ? 1600 : 256}`;
export const faceOf = (id: string): string => `/thumb/face/${id}`;
