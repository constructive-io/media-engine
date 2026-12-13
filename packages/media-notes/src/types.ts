/**
 * The shape of a `media-notes/1` file (docs/MEDIA-NOTES.md in the engine's repository).
 *
 * Every object may carry keys these types do not name: a later version's, or another program's. Readers keep
 * them and skip them; writers write them back as they were.
 */

export const SPEC = 'media-notes/1';
export const SUFFIX = '.media-notes.json';

/** [start, end] in seconds, in the subject's own clock. One instant is [t, t]. */
export type Span = [number, number];
/** [x, y, w, h] in fractions of the picture as displayed: 0,0 top left, 1,1 bottom right. */
export type Box = [number, number, number, number];
/** [x, y] in fractions of the picture. */
export type Point = [number, number];

export interface Where {
  box?: Box;
  point?: Point;
  track?: { t: number; box: Box }[];
  face?: string;
  crop?: { aspect: string; box: Box };
  /** In a take: the camera the place is on, by its hash. */
  camera?: string;
  [key: string]: unknown;
}

export interface Via {
  /** The hash of the file the note was copied from. */
  from: string;
  /** The id of the note there. */
  note: string;
  mapped?: string;
  [key: string]: unknown;
}

export interface Note {
  id: string;
  at: string;
  /** person:ID, model:NAME@VERSION, rule:NAME@VERSION, engine:COMMAND or app:NAME. */
  by: string;
  /** With app:…, the person it speaks for. */
  for?: string;
  kind: string;
  when?: Span;
  where?: Where;
  who?: string[];
  value?: Record<string, unknown>;
  sign?: 1 | -1;
  sure?: number;
  why?: string;
  context?: Record<string, unknown>;
  via?: Via;
  replaces?: string[];
  withdraws?: string[];
  [key: string]: unknown;
}

export interface Member {
  hash?: string;
  name?: string;
  role?: string;
  /** The member's time 0 in the group's clock. */
  offset?: number;
  person?: string;
  [key: string]: unknown;
}

export interface Subject {
  /** video | audio | photo | take | album | other */
  kind: string;
  name?: string;
  bytes?: number;
  /** qh1:… (size and the first and last MiB), set:… for a group. */
  hash?: string;
  sha256?: string;
  dropbox_hash?: string;
  seconds?: number;
  size?: [number, number];
  rate?: number;
  taken?: { at: string; from?: string };
  first_seen?: string;
  members?: Member[];
  [key: string]: unknown;
}

export interface SourceSpan {
  src: Span;
  out: Span;
}

export interface FrameKey {
  out: number;
  box: Box;
}

export interface Source {
  hash?: string;
  name?: string;
  /** Where the file was when the output was made: a hint. */
  path?: string;
  /** picture | sound | music | caption | overlay | reference | previous */
  role?: string;
  spans?: SourceSpan[];
  /** The part of the source picture the output shows. */
  frame?: Box | FrameKey[];
  [key: string]: unknown;
}

export interface Origin {
  made_by: string;
  engine?: string;
  at?: string;
  recipe?: Record<string, unknown>;
  from: Source[];
  [key: string]: unknown;
}

export interface NotesFile {
  spec: typeof SPEC;
  subject: Subject;
  origin?: Origin;
  people?: Record<string, string>;
  notes: Note[];
  [key: string]: unknown;
}

/** The kinds the spec defines. Any other is kept and skipped; one of someone else's is written x-OWNER-NAME. */
export const CORE_KINDS = [
  'person', 'speaker', 'object', 'scene', 'words', 'topic', 'tag', 'description', 'date',
  'interest', 'look', 'crop', 'still', 'camera',
  'moment', 'cut', 'avoid', 'quality', 'filler',
  'verdict', 'pair', 'correction', 'posted', 'result',
  'rating', 'comment', 'metadata',
  'permission', 'private', 'withdraw'
] as const;
