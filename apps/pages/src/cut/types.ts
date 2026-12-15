import type { NoteTold } from '../shared/notes';

// What `media shorts edit` tells its page (python/constructive_media/shorts/cutpage.py, `Editor.state`).

/** A part of a picture: where it starts across and down, and its size, in fractions of the picture. */
export type Box = [number, number, number, number];

/** Where the short's window is on a piece's recording, as the render puts it. */
export type Frame = {
  /** Why no window can be drawn; nothing else is told then. */
  why_not?: string;
  picture?: [number, number];
  /** The window with nothing said: in the middle, as big as it gets. */
  rest?: Box;
  /** Who or what the line follows where it starts. */
  follow?: string;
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
  join: { kind: string; line: number; way?: string; for?: number; lead?: number; trail?: number } | null;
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
};

/** What a page asks to change a piece's framing (`Editor.frame`). */
export type Framing = { box?: Box; zoom?: number; x?: number; y?: number; end?: boolean; follow?: string; reset?: true; pan?: false };
