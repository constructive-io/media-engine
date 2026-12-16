import { type ReactNode, createContext, useContext, useEffect, useMemo, useReducer, useRef } from 'react';
import { createPortal } from 'react-dom';

import { Refused, get, said } from '../shared/api';
import { say } from '../view/result';
import type { Action, Filters, Job, Name, Row, Summary } from './types';

/** What the page keeps between visits, in the browser: where sorted photographs go, and the like. */
export type Prefs = {
  /** The sorted folder. */
  into: string;
  /** Sort a photograph as soon as it is marked done. */
  auto: boolean;
  /** Where the lesser copies of a look-alike go: a folder, or the trash. */
  asideTo: 'aside' | 'trash';
  /** The folder for them. Empty: `Duplicates` beside the sorted folder. */
  aside: string;
  /** How wide a thumbnail is in the grid. */
  size: number;
  /** One photograph at a time, or all of them. */
  view: 'one' | 'grid';
  /** Faces set aside are drawn on the photograph too. */
  ignored: boolean;
  /** The faces are drawn on the photograph. */
  boxes: boolean;
  /** What is known of the photograph is shown beside it. */
  panel: boolean;
};

const PREFS: Prefs = { into: '', auto: false, asideTo: 'aside', aside: '', size: 170, view: 'one', ignored: false, boxes: true, panel: false };

export function keptPrefs(): Prefs {
  try {
    return { ...PREFS, ...(JSON.parse(localStorage.getItem('media-photos:prefs') ?? '{}') as Partial<Prefs>) };
  } catch {
    return PREFS;
  }
}
export function keepPrefs(prefs: Prefs): void {
  try {
    localStorage.setItem('media-photos:prefs', JSON.stringify(prefs));
  } catch {
    /* nowhere to keep it: it is as it was next time */
  }
}

/** Where lesser copies go when no folder is said: `Duplicates` beside the sorted folder. */
export const besideSorted = (into: string): string => {
  const folder = into.trim().replace(/\/+$/, '');
  return folder.includes('/') ? `${folder.slice(0, folder.lastIndexOf('/'))}/Duplicates` : '';
};
export const asideOf = (prefs: Prefs): string => prefs.aside.trim() || besideSorted(prefs.into);

export const refused = (error: unknown) => say.error({ message: error instanceof Refused ? 'That was not done' : 'The engine did not answer', description: said(error) });

export type Section = 'photos' | 'faces' | 'people' | 'sort' | 'alike';

/** What every part of the page is given: what there is, and how to ask for what is not its own to do. */
export type Page = {
  summary: Summary;
  names: Name[];
  /** Counted up whenever something about the photographs changed: lists made before it are asked for again. */
  version: number;
  /** Ask again what there is, after something changed. */
  refresh(): Promise<void>;
  prefs: Prefs;
  setPrefs(change: Partial<Prefs>): void;
  /** Open the card for something that touches files, or says a lot at once. */
  act(action: Action): void;
  /** Show these photographs, one at a time, over whatever is shown. */
  look(ids: string[], at: number): void;
  reveal(what: { photo: string } | { path: string }): void;
  copyPath(path: string): void;
  go(section: Section, filters?: Partial<Filters>, part?: 'groups' | 'suggested'): void;
  /** Put a batch back: the one named, or the latest. */
  undo(batch?: string): Promise<void>;
  job: Job | null;
  /** Photographs are shown over the page: the page under them leaves the keys alone. */
  covered: boolean;
  start(body: { what: Job['what']; folder?: string }): Promise<void>;
};

export const PageContext = createContext<Page | null>(null);
export const usePage = (): Page => useContext(PageContext)!;

const PAGE = 200;

function asked(filters: Filters): Record<string, string> {
  const query: Record<string, string> = {};
  if (filters.who) query.who = filters.who;
  if (filters.year) query.year = filters.year;
  if (filters.undated) query.undated = '1';
  if (filters.unsorted) query.unsorted = '1';
  if (filters.unnamed) query.unnamed = '1';
  if (filters.folder.trim()) query.folder = filters.folder.trim();
  return query;
}

/** The photographs the filters ask for, a page at a time as they are needed: only what is in sight is asked for, so
 * a collection of tens of thousands is as quick as one of ten. */
export type PhotoList = {
  /** How many there are; null until the engine has said. */
  total: number | null;
  problem: string | null;
  /** The photograph at a place in the list, or undefined while it is being asked for. */
  at(index: number): Row | undefined;
  /** Every id the filters ask for, in order. */
  ids(): Promise<string[]>;
  /** Where a photograph is in what has been read of the list, if it is there. */
  find(id: string): number | null;
};

export function usePhotoList(filters: Filters, version: number): PhotoList {
  const query = useMemo(() => asked(filters), [filters]);
  const key = JSON.stringify(query);
  const store = useRef({ key: '', total: null as number | null, problem: null as string | null, pages: new Map<number, { version: number; rows: Row[] }>(), asking: new Set<string>(), wanted: new Set<number>() });
  const [, redraw] = useReducer((n: number) => n + 1, 0);
  const now = store.current;
  if (now.key !== key) {
    now.key = key;
    now.total = null;
    now.problem = null;
    now.pages = new Map();
  }

  const load = (page: number) => {
    const name = `${key}|${version}|${page}`;
    if (now.asking.has(name)) return;
    now.asking.add(name);
    get<{ total: number; photos: Row[] }>('/api/photos', { ...query, offset: page * PAGE, limit: PAGE })
      .then((told) => {
        if (store.current.key !== key) return;
        now.total = told.total;
        now.problem = null;
        now.pages.set(page, { version, rows: told.photos });
        // What is past the end now is let go.
        for (const held of [...now.pages.keys()]) if (held * PAGE >= Math.max(told.total, 1)) now.pages.delete(held);
        redraw();
      })
      .catch((error) => {
        if (store.current.key !== key) return;
        now.problem = said(error);
        redraw();
      })
      .finally(() => now.asking.delete(name));
  };

  // What a draw found missing, or out of date, is asked for once the draw is over.
  useEffect(() => {
    const first = now.pages.get(0);
    if (!first || first.version !== version) now.wanted.add(0);
    for (const page of now.wanted) load(page);
    now.wanted.clear();
  });

  return {
    total: now.total,
    problem: now.problem,
    at(index) {
      if (index < 0 || (now.total != null && index >= now.total)) return undefined;
      const page = Math.floor(index / PAGE);
      const held = now.pages.get(page);
      if (!held || held.version !== version) now.wanted.add(page);
      return held?.rows[index % PAGE];
    },
    ids: () => get<{ ids: string[] }>('/api/photo-ids', query).then((told) => told.ids),
    find(id) {
      for (const [page, held] of now.pages) {
        const at = held.rows.findIndex((row) => row.id === id);
        if (at >= 0) return page * PAGE + at;
      }
      return null;
    },
  };
}

/**
 * The page's keys, for the part of it that is shown: not while something is typed, not while a card, a menu or a
 * popover is open, and never with Cmd, Ctrl or Alt held (those are the browser's) unless the part asks for them.
 */
export function useKeys(pressed: (key: string, event: KeyboardEvent) => boolean | void, on = true): void {
  const handler = useRef(pressed);
  handler.current = pressed;
  useEffect(() => {
    if (!on) return;
    const down = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement;
      if (/INPUT|TEXTAREA|SELECT/.test(target.tagName) || target.isContentEditable) return;
      if (document.querySelector('[role="dialog"], [role="alertdialog"], [role="menu"], [role="listbox"][data-open]')) return;
      if (event.altKey) return;
      if (target.getAttribute('role') === 'slider') return;
      const key = event.key.length === 1 ? event.key.toLowerCase() : event.key;
      if (handler.current(key, event)) event.preventDefault();
    };
    window.addEventListener('keydown', down);
    return () => window.removeEventListener('keydown', down);
  }, [on]);
}

/** Where a part of the page puts its own controls: in the header, beside what is there for every part. */
export const ToolsContext = createContext<HTMLElement | null>(null);
export function SectionTools({ children }: { children: ReactNode }) {
  const slot = useContext(ToolsContext);
  return slot ? createPortal(children, slot) : null;
}

/**
 * Whether Enter is the page's to use: nothing that Enter presses is under the keys. A tab or a toggle that is
 * already on does not count: it was clicked to get here, and pressing it again does nothing.
 */
export function enterIsFree(event: KeyboardEvent): boolean {
  const target = event.target as HTMLElement;
  if (!/^(BUTTON|A)$/.test(target.tagName)) return true;
  const on = target.getAttribute('aria-selected') === 'true' || target.getAttribute('aria-pressed') === 'true';
  return on && !!target.closest('[role="tablist"], [data-slot="section-tools"]');
}

/**
 * A tab or a toggle clicked with the mouse lets go of the keys, so the arrows go on moving through what is shown
 * and not through the tabs. One reached with the keyboard keeps them.
 */
export function letGo(event: { detail: number; target: EventTarget }): void {
  if (event.detail > 0) (event.target as HTMLElement).closest('button')?.blur();
}
