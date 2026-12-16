import type { NoteTold } from '../shared/notes';

// What `media shorts edit` tells its page (python/constructive_media/shorts/cutpage.py, `Editor.state`).

/** A part of a picture: where it starts across and down, and its size, in fractions of the picture. */
export type Box = [number, number, number, number];

/** Where the short's window is on a piece's recording, as the render puts it. */
export type Frame = {
  /** Why no window can be drawn; nothing else is told then. */
  why_not?: string;
  picture?: [number, number];
  /** The short's size, in pixels. */
  size?: [number, number];
  /** The window with nothing said: in the middle, as big as it gets. */
  rest?: Box;
  /** Who or what the line follows where it starts. */
  follow?: string;
  /** Everything it follows through the piece, in order. */
  follows?: string[];
  /** Who the render frames on when it is made, where the window is not known until then. */
  chooses?: string | null;
  /** The whole picture is shown, fitted into the short. */
  whole?: boolean;
  /** The window through the piece: seconds into it, and the box. Null when the render chooses. */
  boxes?: [number, Box][] | null;
  /** The line says something of its own framing. */
  said?: boolean;
  /** The line moves the window from its start to its end. */
  pan?: boolean;
  /** The line has keys at times of their own, which the page leaves alone. */
  timed?: boolean;
  /** The line has keys or frames at its words. */
  inline?: boolean;
  zoom?: [number, number];
  x?: [number, number];
  y?: [number, number];
  /** Where a move ends. */
  ends?: { zoom: number; x: number; y: number; box: Box };
};

/** One of a line's words, as it is written between spaces: how it is said (which is what times it) and how the
 * captions show it. */
export type Word = {
  said: string;
  /** Empty when it is said and has no caption. */
  shown: string;
  /** Where among the line's said words it starts, and how many of them it is. */
  word: number;
  count: number;
  /** Plain words: not a span with settings of its own, which the page leaves alone. */
  plain: boolean;
  /** When it is said, in seconds into the piece; null when that cannot be told. */
  at: number | null;
  to: number | null;
};

/** A key among a line's words (`<key zoom:1.3>`): the framing changes as that word is said. */
export type Key = {
  n: number;
  kind: 'key' | 'frame';
  /** The said word it stands before. */
  word: number;
  at: number;
  zoom?: number;
  x?: number;
  y?: number;
  follow?: string;
  /** How it is reached: `hold` jumps to it. */
  ease: string;
  /** Nothing in it but what a key says: the page can change it. */
  plain: boolean;
};

/** A line's words, the keys among them, and its captions as the render would cut them. */
export type Text = {
  words: Word[];
  keys: Key[];
  /** Why the page leaves this line's words to the file. */
  why_not: string | null;
  /** Seconds into the piece from and to, and the words shown then. */
  captions: [number, number, string][];
  style: string | null;
  /** What the line says of itself, as written. */
  says: Record<string, string>;
};

export type Join = { kind: string; line: number; way?: string; for?: number; lead?: number; trail?: number; settle?: string | number };

export type Piece = {
  line: number;
  who: string;
  words: string;
  start: number;
  end: number;
  a: number;
  b: number;
  plays_to: number;
  source: string | null;
  camera: string | null;
  join: Join | null;
  /** The name card written before it. */
  name: { line: number; title: string; subtitle?: string; for?: number; at?: string | number } | null;
  /** What the line says of its own captions, fit, settling and grade. */
  says: { caption?: string; fit?: string; settle?: string | number; grade?: string };
  /** Its words; null for a dropped piece. */
  text: Text | null;
  dropped: boolean;
  at: number | null;
  file: number | null;
  offset: number;
  shown: string | null;
  why_not: string | null;
  notes: NoteTold[];
  frame: Frame | null;
};

/** Something the engine does beside the page: making a small copy, working out the framing. */
export type Job = { state: 'idle' | 'running' | 'done' | 'failed'; rev?: string; said?: string; notes?: string[]; lines?: string[] };

export type Cut = {
  script: string;
  rev: string;
  aspect: string;
  seconds: number;
  pieces: Piece[];
  problems: string[];
  loose: NoteTold[];
  by: string;
  notes_file: string;
  decisions: string[];
  cast: string[];
  /** Everyone a line may be said by. */
  speakers: string[];
  look: Look;
  /** The recordings the script cuts from: a piece can be added from one. */
  sources: { file: number; name: string; shown: string | null; words: boolean }[];
  /** Every way one piece may follow another, each with the ways it may go. */
  joins: Record<string, string[]>;
  /** The short is cut from a take. */
  take: boolean;
  follows: string[];
  zooms: [number, number];
  undo: string | null;
  render: Job;
  working: Job;
  command: string;
  /** After a move or a framing: the line the piece is on now. */
  line?: number;
  /** After a note: the files it was written in. */
  written?: string[];
  /** After a change to a key: which of the line's keys it is now. */
  key?: number | null;
};

/** How the whole short looks, as the render reads it. */
export type Look = {
  captions: {
    style: string;
    colour?: string;
    highlight?: string;
    box?: string;
    font?: string;
    size?: number;
    shade?: boolean | number;
    at?: string | number;
    upper: boolean;
    /** Where their middle is, as a share of the height from the top. */
    place: number;
  };
  aspect: string;
  loud: number;
  grade: { log?: boolean; contrast?: number; saturation?: number; brightness?: number; warmth?: number; lut?: string };
  aspects: string[];
  styles: string[];
};

/** What a page asks to change a key at a word (`Editor.key`). */
export type KeyAsked = { box?: Box; zoom?: number; ease?: string; follow?: string | null; remove?: true; word?: number };

/** What a page asks to change a piece's framing (`Editor.frame`). */
export type Framing = { box?: Box; zoom?: number; x?: number; y?: number; end?: boolean; follow?: string; reset?: true; pan?: false };
