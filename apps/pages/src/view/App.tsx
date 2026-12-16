import { Alert, AlertAction, AlertDescription, AlertTitle } from '@constructive-io/ui/alert';
import { Badge } from '@constructive-io/ui/badge';
import { Button } from '@constructive-io/ui/button';
import { DropdownMenu, DropdownMenuCheckboxItem, DropdownMenuContent, DropdownMenuGroup, DropdownMenuLabel, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuSeparator, DropdownMenuTrigger } from '@constructive-io/ui/dropdown-menu';
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@constructive-io/ui/empty';
import { Input } from '@constructive-io/ui/input';
import { Popover, PopoverContent, PopoverTrigger } from '@constructive-io/ui/popover';
import { Progress } from '@constructive-io/ui/progress';
import { Slider } from '@constructive-io/ui/slider';
import { Spinner } from '@constructive-io/ui/spinner';
import { ToggleGroup, ToggleGroupItem } from '@constructive-io/ui/toggle-group';
import { ArrowDownUp, CircleHelp, Ellipsis, FolderSearch, Grid3x3, Image, Info, ListFilter, MessageSquare, PanelRight, PartyPopper, ScanLine, Tag, X } from 'lucide-react';
import { type MouseEvent, useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { Keys } from '../shared/Keys';
import { Refused, get, post, said } from '../shared/api';
import { cn } from '../shared/cn';
import { Details } from './Details';
import { ActionCard } from './Dialogs';
import { FilterButton, FilterChips, active } from './Filters';
import { Filmstrip } from './Filmstrip';
import { Frame } from './Frame';
import { Grid } from './Grid';
import { type Box, Loupe } from './Loupe';
import { type Asks, ExportMenu, FileContext, FileItems, FileMenu } from './Menus';
import { stretchSaid } from './Timeline';
import { Flags, Stars, Tip } from './bits';
import { dismissToasts, resultToast, say } from './result';
import { type Action, type Detail, type FileRow, type Filters, type Flag, type Listing, NO_FILTERS, type Note, type Sort, type Span, type Whole, base, count, keyOf, passes, rated, sorted } from './types';

const KEYS = [
  {
    title: 'Going through the files',
    keys: [
      { keys: ['←', '→'], does: 'The file before, the file after' },
      { keys: ['Space'], does: 'Play or pause' },
      { keys: ['G'], does: 'The grid, or back to one file' },
      { keys: ['Enter'], does: 'Open the file chosen in the grid' },
      { keys: ['Esc'], does: 'Let go of a mark, or close what is open' },
      { keys: ['F'], does: 'Filters' },
    ],
  },
  {
    title: 'Rating',
    keys: [
      { keys: ['1', '–', '5'], does: 'Stars' },
      { keys: ['0'], does: 'No stars' },
      { keys: ['P'], does: 'Pick' },
      { keys: ['X'], does: 'Reject' },
      { keys: ['U'], does: 'Neither picked nor rejected' },
    ],
  },
  {
    title: 'A stretch, a place, a word',
    keys: [
      { keys: ['I'], does: 'A stretch starts here' },
      { keys: ['O'], does: 'A stretch ends here' },
      { keys: ['Shift', 'drag'], does: 'Mark a place in the picture' },
      { keys: ['T'], does: 'Add a tag' },
      { keys: ['C'], does: 'Add a comment' },
      { keys: ['D'], does: 'Tags, comments and details' },
      { keys: ['M'], does: 'Sound on or off' },
    ],
  },
  {
    title: 'In the grid',
    keys: [
      { keys: ['←', '↑', '↓', '→'], does: 'Move' },
      { keys: ['Shift', 'arrow'], does: 'Select more' },
      { keys: ['⌘ / Ctrl', 'A'], does: 'Select everything shown' },
      { keys: ['⌘ / Ctrl', 'click'], does: 'Select one more, or one fewer' },
      { keys: ['?'], does: 'These keys' },
    ],
  },
];

const SORTS: Record<Sort, string> = { name: 'Name', date: 'Date, newest first', stars: 'Stars, most first', kind: 'Kind' };

function kept<T>(name: string, otherwise: T): T {
  try {
    const found = localStorage.getItem(`media-view:${name}`);
    return found == null ? otherwise : (JSON.parse(found) as T);
  } catch {
    return otherwise;
  }
}
function keep(name: string, value: unknown): void {
  try {
    localStorage.setItem(`media-view:${name}`, JSON.stringify(value));
  } catch {
    /* nowhere to keep it: it is as it was next time */
  }
}

const refused = (error: unknown) => say.error({ message: error instanceof Refused ? 'That was not done' : 'The engine did not answer', description: said(error) });

export function App() {
  const [listing, setListing] = useState<Listing | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [view, setView] = useState<'loupe' | 'grid'>('loupe');
  const [filters, setFiltersTo] = useState<Filters>(NO_FILTERS);
  const [sort, setSort] = useState<Sort>(() => kept('sort', 'name'));
  const [size, setSize] = useState<number>(() => kept('size', 180));
  const [advance, setAdvance] = useState<boolean>(() => kept('advance', false));
  const [hinted, setHinted] = useState<boolean>(() => kept('hinted', false));
  const [current, setCurrent] = useState<string | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [stay, setStay] = useState<Set<string>>(new Set()); // changed so the filters no longer show them: shown until left
  const [detail, setDetail] = useState<Detail | null>(null);
  const [span, setSpan] = useState<[number, number] | null>(null);
  const [box, setBox] = useState<Box | null>(null);
  const [marking, setMarking] = useState(false);
  const [panel, setPanel] = useState(false);
  const [filtering, setFiltering] = useState(false);
  const [keys, setKeys] = useState(false);
  const [action, setAction] = useState<Action | null>(null);
  const [saved, setSaved] = useState(0);
  const [menuOn, setMenuOn] = useState<FileRow[]>([]);
  const [tagging, setTagging] = useState('');

  /** Other filters: what was kept in sight under the old ones is let go. */
  const setFilters = useCallback((next: Filters) => {
    setStay(new Set());
    setFiltersTo(next);
  }, []);
  const media = useRef<HTMLMediaElement | null>(null);
  const columns = useRef(1);
  const anchor = useRef<string | null>(null);
  const place = useRef(0);
  const tagInput = useRef<HTMLInputElement>(null);
  const commentInput = useRef<HTMLTextAreaElement>(null);
  const flash = useRef(0);

  const files = listing?.files ?? [];
  const made = listing?.made ?? '';
  const byKey = useMemo(() => new Map(files.map((file) => [keyOf(file), file])), [files]);
  const visible = useMemo(() => sorted(files.filter((file) => passes(file, filters) || stay.has(keyOf(file))), sort), [files, filters, sort, stay]);
  const here = useMemo(() => files.filter((file) => !file.floor), [files]);
  const done = useMemo(() => here.filter(rated).length, [here]);
  const togo = here.length - done;
  const file = current ? (byKey.get(current) ?? null) : null;
  const at = file ? visible.indexOf(file) : -1;
  const chosen = useMemo(() => visible.filter((one) => selected.has(keyOf(one))), [visible, selected]);
  /** The files an action is about: those selected in the grid, or the one shown. */
  const subject = view === 'grid' ? chosen : file ? [file] : [];

  const load = useCallback(async () => {
    try {
      setListing(await get<Listing>('/api/files'));
      setProblem(null);
    } catch (error) {
      setProblem(said(error));
    }
  }, []);
  useEffect(() => void load(), [load]);

  useEffect(() => {
    if (listing) document.title = `${base(listing.folder) || listing.folder} · Media view`;
  }, [listing]);

  // There is always a file shown when there is one to show: the one that was, or the one where it was.
  useEffect(() => {
    if (!listing) return;
    if (at >= 0) {
      place.current = at;
      return;
    }
    const next = visible[Math.min(place.current, visible.length - 1)] ?? null;
    setCurrent(next ? keyOf(next) : null);
  }, [listing, visible, at]);

  // A mark is of the file it was made on, and of no other: however another file comes to be shown (a step, a
  // click, or the file shown no longer passing the filters), nothing marked is carried to it.
  useEffect(() => {
    setSpan(null);
    setBox(null);
    setMarking(false);
  }, [current]);

  // A file that is gone (moved, or the list made again) is no longer selected.
  useEffect(() => {
    setSelected((was) => {
      const still = new Set([...was].filter((key) => byKey.has(key)));
      return still.size === was.size ? was : still;
    });
  }, [byKey]);

  // Everything said of the file shown: asked for whenever another is shown.
  const number = file?.i;
  useEffect(() => {
    setDetail(null);
    if (number == null) return;
    let stale = false;
    get<Detail>('/api/file', { i: number })
      .then((told) => !stale && setDetail(told))
      .catch((error) => !stale && refused(error));
    return () => {
      stale = true;
    };
  }, [number, made, current]);

  const show = useCallback((next: FileRow | null) => {
    const key = next ? keyOf(next) : null;
    setCurrent((was) => {
      if (was !== key) {
        setSpan(null);
        setBox(null);
        setMarking(false);
        setStay((old) => (old.size && !(old.size === 1 && key && old.has(key)) ? new Set(key && old.has(key) ? [key] : []) : old));
      }
      return key;
    });
  }, []);

  /** Take what the engine now says of some files, and keep in sight those the filters would hide. */
  const took = useCallback(
    (told: ({ i: number } & Whole)[]) => {
      setListing((was) => {
        if (!was) return was;
        const next = [...was.files];
        for (const one of told) if (next[one.i]) next[one.i] = { ...next[one.i], stars: one.stars, flag: one.flag, tags: one.tags, comments: one.comments, stretches: one.stretches };
        return { ...was, files: next };
      });
      setStay((was) => {
        const next = new Set(was);
        for (const one of told) {
          const row = files[one.i];
          if (row) next.add(keyOf(row));
        }
        return next;
      });
      setSaved((n) => n + 1);
      window.clearTimeout(flash.current);
      flash.current = window.setTimeout(() => setSaved(0), 1500);
    },
    [files],
  );

  /** Say something of one file. What the engine refuses is said, and nothing changes. */
  const sayOf = useCallback(
    async (path: string, body: object, of: FileRow | null = file): Promise<Detail | null> => {
      if (!of) return null;
      try {
        const told = await post<Detail>(path, { i: of.i, ...body });
        took([told]);
        setDetail((was) => (was && was.i === told.i && was.name === told.name ? told : was));
        return told;
      } catch (error) {
        refused(error);
        return null;
      }
    },
    [file, took],
  );

  /** Say one thing of every file selected, in one request. */
  const sayOfAll = useCallback(
    async (body: { stars?: number; flag?: Flag; tag?: string }, of: FileRow[], words: string) => {
      if (!of.length) return;
      try {
        const told = await post<{ files: ({ i: number } & Whole)[]; left: string[] }>('/api/batch', { files: of.map((one) => one.i), ...body });
        took(told.files);
        if (told.left.length) say.warning({ message: `${count(told.left.length, 'file')} could not be changed`, description: told.left[0] });
        else say.success({ message: `${count(told.files.length, 'file')}: ${words}` });
        if (file && of.includes(file)) get<Detail>('/api/file', { i: file.i }).then(setDetail).catch(() => undefined);
      } catch (error) {
        refused(error);
      }
    },
    [took, file],
  );

  const step = useCallback(
    (by: number) => {
      if (!visible.length) return;
      const from = at < 0 ? 0 : at;
      const to = Math.max(0, Math.min(visible.length - 1, from + by));
      if (to === from && current && stay.has(current) && file && !passes(file, filters)) return setStay(new Set()); // the last of them, rated: let it go
      show(visible[to]);
    },
    [visible, at, current, stay, file, filters, show],
  );

  // The rating, or the pick, that stands on just the marked stretch.
  const onSpan = (kind: 'rating' | 'moment'): Note | null => {
    if (!detail || !span) return null;
    const same = (note: Note) => note.spans.some((one) => one && Math.abs((one[0] ?? 0) - span[0]) < 0.05 && Math.abs((one[1] ?? Infinity) - span[1]) < 0.05);
    return detail.notes.find((note) => note.kind === kind && !note.box && !note.point && same(note) && (kind !== 'moment' || note.value.label === 'pick')) ?? null;
  };
  const spanStars = span ? (onSpan('rating')?.value.stars ?? 0) : 0;
  const spanFlagged = span ? onSpan('moment') : null;
  const spanFlag: Flag = spanFlagged ? (spanFlagged.sign === -1 ? 'reject' : 'pick') : null;

  const rate = async (stars: number) => {
    if (view === 'grid') return sayOfAll({ stars }, chosen, stars ? `${stars} star${stars > 1 ? 's' : ''}` : 'no stars');
    if (!file) return;
    const on = file;
    if (span) {
      const standing = onSpan('rating');
      return void (!stars && standing ? sayOf('/api/withdraw', { id: standing.id }) : sayOf('/api/rate', { stars, when: span }));
    }
    if ((await sayOf('/api/rate', { stars })) && stars && advance && keyOf(on) === current) step(1);
  };
  const flag = async (what: Flag) => {
    if (view === 'grid') return sayOfAll({ flag: what }, chosen, what === 'pick' ? 'picked' : what === 'reject' ? 'rejected' : 'neither picked nor rejected');
    if (!file) return;
    const on = file;
    if (span) {
      const standing = onSpan('moment');
      return void (!what && standing ? sayOf('/api/withdraw', { id: standing.id }) : sayOf('/api/flag', { flag: what, when: span }));
    }
    if ((await sayOf('/api/flag', { flag: what })) && what && advance && keyOf(on) === current) step(1);
  };
  /** Pick or reject from a key: the same key again takes it back. */
  const toggleFlag = (what: 'pick' | 'reject') => {
    if (view === 'grid') return flag(chosen.length > 0 && chosen.every((one) => one.flag === what) ? null : what);
    return flag((span ? spanFlag : file?.flag) === what ? null : what);
  };

  /** What a tag or a comment is about: the stretch marked, the place marked, or the whole file. */
  const scope = (): object => {
    const out: { when?: [number, number]; where?: { box: Box } } = {};
    if (span) out.when = span;
    if (box) {
      out.where = { box };
      const player = media.current;
      if (!span && player && player.tagName === 'VIDEO') out.when = [player.currentTime, player.currentTime];
    }
    return out;
  };
  const scopeSaid = [span ? `the stretch ${stretchSaid(span)}` : '', box ? 'the marked place' : ''].filter(Boolean).join(', ') || null;

  const addTags = async (labels: string[]) => {
    const on = file;
    const where = scope();
    for (const label of labels) await sayOf('/api/tag', { label, ...where }, on);
    if (box) setBox(null);
  };
  const addComment = async (text: string): Promise<boolean> => {
    const told = await sayOf('/api/comment', { text, ...scope() });
    if (told && box) setBox(null);
    if (told) say.success({ message: 'Comment saved' });
    return !!told;
  };

  const openPanel = (focus?: 'tag' | 'comment') => {
    setPanel(true);
    if (focus) window.setTimeout(() => (focus === 'tag' ? tagInput.current : commentInput.current)?.focus(), 30);
  };

  const mark = (which: 'in' | 'out') => {
    const player = media.current;
    if (!player || !Number.isFinite(player.duration)) return;
    const now = Math.round(player.currentTime * 100) / 100;
    const next: [number, number] = which === 'in' ? [now, span && span[1] > now ? span[1] : Math.round(player.duration * 100) / 100] : [span && span[0] < now ? span[0] : 0, now];
    if (next[1] - next[0] >= 0.05) setSpan(next);
  };

  // The grid: one chosen, more with Shift or Cmd.
  const choose = useCallback(
    (on: FileRow, how: 'one' | 'range' | 'toggle') => {
      const key = keyOf(on);
      if (how === 'range' && anchor.current) {
        const from = visible.findIndex((one) => keyOf(one) === anchor.current);
        const to = visible.indexOf(on);
        if (from >= 0 && to >= 0) setSelected(new Set(visible.slice(Math.min(from, to), Math.max(from, to) + 1).map(keyOf)));
      } else if (how === 'toggle') {
        setSelected((was) => {
          const next = new Set(was);
          if (next.has(key)) next.delete(key);
          else next.add(key);
          return next;
        });
        anchor.current = key;
      } else {
        setSelected(new Set([key]));
        anchor.current = key;
      }
      show(on);
    },
    [visible, show],
  );
  const open = useCallback(
    (on: FileRow) => {
      show(on);
      setView('loupe');
    },
    [show],
  );
  const toGrid = () => {
    media.current?.pause();
    // the grid says things of whole files: no stretch or place marked on one file is kept under it
    setSpan(null);
    setBox(null);
    setMarking(false);
    if (file) {
      setSelected((was) => (was.size > 1 && was.has(keyOf(file)) ? was : new Set([keyOf(file)])));
      anchor.current = keyOf(file);
    }
    setView('grid');
  };
  const menu = useCallback(
    (on: FileRow, _event: MouseEvent) => {
      const key = keyOf(on);
      setMenuOn(view === 'grid' && selected.has(key) && selected.size > 1 ? visible.filter((one) => selected.has(keyOf(one))) : [on]);
    },
    [view, selected, visible],
  );
  const setColumns = useCallback((n: number) => void (columns.current = n), []);

  const asks: Asks = useMemo(
    () => ({
      act: (next) => {
        media.current?.pause();
        dismissToasts(); // what an earlier one said is not left over the card
        setAction(next);
      },
      reveal: (what) => void post('/api/reveal', what).catch(refused),
      copyPath: async (of) => {
        try {
          const path = of ? (await get<Detail>('/api/file', { i: of.i })).path : (listing?.folder ?? '');
          await navigator.clipboard.writeText(path);
          say.success({ message: 'Path copied', description: path });
        } catch (error) {
          refused(error);
        }
      },
    }),
    [listing?.folder],
  );

  const undo = async (id: string) => {
    try {
      const told = await post<{ back: number; left: string[]; notes: string[] }>('/api/undo', { id });
      await load();
      if (told.left.length) say.warning({ message: `Put back ${count(told.back, 'file')}; ${told.left.length} could not be`, description: told.left[0] });
      else if (told.notes.length) say.warning({ message: `Put back ${count(told.back, 'file')}, but a note could not be written`, description: told.notes[0] });
      else say.success({ message: `Undone: ${count(told.back, 'file')} put back where ${told.back === 1 ? 'it was' : 'they were'}` });
    } catch (error) {
      refused(error);
    }
  };

  const dismissHint = () => {
    setHinted(true);
    keep('hinted', true);
  };

  // The keys. What is typed into a field is the field's; while a card or a menu is open, the keys are its.
  const handlers = useRef({ step, rate, flag, toggleFlag, mark, toGrid, open, openPanel, choose });
  handlers.current = { step, rate, flag, toggleFlag, mark, toGrid, open, openPanel, choose };
  const now = useRef({ view, visible, at, span, box, marking, selected, file, panel });
  now.current = { view, visible, at, span, box, marking, selected, file, panel };
  useEffect(() => {
    const pressed = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement;
      if (/INPUT|TEXTAREA|SELECT/.test(target.tagName) || target.isContentEditable) return;
      if (document.querySelector('[role="dialog"], [role="alertdialog"], [role="menu"]')) return;
      const h = handlers.current;
      const on = now.current;
      const key = event.key.length === 1 ? event.key.toLowerCase() : event.key;
      if ((event.metaKey || event.ctrlKey) && key === 'a' && on.view === 'grid') {
        event.preventDefault();
        return setSelected(new Set(on.visible.map(keyOf)));
      }
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (target.getAttribute('role') === 'slider') return;
      if (key === '?') return setKeys(true);
      if (key === 'Escape') {
        if (on.span || on.box || on.marking) {
          setSpan(null);
          setBox(null);
          setMarking(false);
        } else if (on.view === 'grid' && on.selected.size > 1) setSelected(new Set(on.file ? [keyOf(on.file)] : []));
        else if (on.panel) setPanel(false);
        return; // Esc never leaves the view: G does
      }
      const player = media.current;
      if (key.startsWith('Arrow')) {
        if (on.view === 'loupe') {
          if (key === 'ArrowRight' || key === 'ArrowLeft') h.step(key === 'ArrowRight' ? 1 : -1);
          else return;
        } else {
          const by = key === 'ArrowRight' ? 1 : key === 'ArrowLeft' ? -1 : key === 'ArrowDown' ? columns.current : -columns.current;
          const to = on.visible[Math.max(0, Math.min(on.visible.length - 1, (on.at < 0 ? 0 : on.at) + by))];
          if (to) h.choose(to, event.shiftKey ? 'range' : 'one');
        }
      } else if (key >= '0' && key <= '5') void h.rate(Number(key));
      else if (key === 'p') void h.toggleFlag('pick');
      else if (key === 'x') void h.toggleFlag('reject');
      else if (key === 'u') void h.flag(null);
      else if (key === 'g') on.view === 'grid' ? on.file && h.open(on.file) : h.toGrid();
      else if (key === 'Enter' && on.view === 'grid' && on.file && target.tagName !== 'BUTTON') h.open(on.file);
      else if (key === 'f') setFiltering(true);
      else if (key === 'd') setPanel((was) => !was);
      else if (key === 't' && on.view === 'loupe') h.openPanel('tag');
      else if (key === 'c' && on.view === 'loupe') h.openPanel('comment');
      else if (key === ' ' && player && on.view === 'loupe' && target.tagName !== 'BUTTON') player.paused ? void player.play().catch(() => undefined) : player.pause();
      else if ((key === 'i' || key === 'o') && on.view === 'loupe') h.mark(key === 'i' ? 'in' : 'out');
      else if (key === 'm' && player) player.muted = !player.muted;
      else return;
      event.preventDefault();
    };
    window.addEventListener('keydown', pressed);
    return () => window.removeEventListener('keydown', pressed);
  }, []);

  // A button clicked with the pointer does not keep the keys: Space plays, and does not press it again.
  useEffect(() => {
    const clicked = (event: globalThis.MouseEvent) => {
      if (event.detail === 0) return; // pressed with a key: the focus is where it was put
      const button = (event.target as HTMLElement).closest?.('button');
      if (button && button.closest('[data-slot="file-bar"], [data-slot="batch-bar"], [data-slot="filmstrip"], [data-slot="timeline"], [data-slot="grid-bar"]') && !button.hasAttribute('aria-haspopup')) button.blur();
    };
    document.addEventListener('click', clicked);
    return () => document.removeEventListener('click', clicked);
  }, []);

  if (!listing)
    return (
      <Frame title="Media view">
        {problem ? (
          <Alert variant="destructive">
            <AlertDescription>{problem}</AlertDescription>
          </Alert>
        ) : (
          <div className="flex items-center gap-2 text-sm text-muted-foreground">
            <Spinner decorative /> Reading the folder
          </div>
        )}
      </Frame>
    );

  const onFloor = files.length - here.length;
  const filtered = active(filters).length > 0;
  const allRated = here.length > 0 && togo === 0;
  const picks = here.filter((one) => one.flag === 'pick').length;
  const rejects = here.filter((one) => one.flag === 'reject').length;
  const common = <T,>(read: (one: FileRow) => T, none: T): T => (chosen.length && chosen.every((one) => read(one) === read(chosen[0])) ? read(chosen[0]) : none);

  const progress = here.length > 0 && (
    <div className="flex min-w-0 items-center gap-2.5 text-sm" data-slot="progress">
      <Progress value={done} max={here.length} className="w-28 max-sm:w-20" aria-label="How much of the folder is rated" />
      <span className="tabular whitespace-nowrap text-muted-foreground" data-slot="progress-said">
        {done.toLocaleString()} of {here.length.toLocaleString()} rated
      </span>
      {allRated ? (
        <Badge variant="success" data-slot="all-rated">
          All rated
        </Badge>
      ) : (
        <Tip text="Show only what has no stars and no pick or reject yet" side="bottom">
          <Button variant="link" size="sm" className="h-auto px-0" data-slot="to-go" onClick={() => setFilters({ ...NO_FILTERS, rated: 'todo' })}>
            {togo.toLocaleString()} to go
          </Button>
        </Tip>
      )}
      {onFloor > 0 && (
        <Tip text="Files of this folder that were moved to the cutting room floor. Click to see them" side="bottom">
          <button type="button" className="whitespace-nowrap text-xs text-muted-foreground underline-offset-2 outline-none hover:underline focus-visible:underline max-md:hidden" onClick={() => setFilters({ ...NO_FILTERS, place: 'floor' })}>
            {onFloor.toLocaleString()} on the floor
          </button>
        </Tip>
      )}
    </div>
  );

  const actions = (
    <>
      <FilterButton filters={filters} onChange={setFilters} open={filtering} onOpenChange={setFiltering} />
      <DropdownMenu>
        <Tip text="How the files are ordered, and what happens after a rating" side="bottom">
          <DropdownMenuTrigger asChild>
            <Button variant="outline" size="sm" data-slot="sort-button" aria-label="Sort and options">
              <ArrowDownUp />
              <span className="max-md:hidden">Sort</span>
            </Button>
          </DropdownMenuTrigger>
        </Tip>
        <DropdownMenuContent align="end" className="w-64">
          <DropdownMenuGroup>
            <DropdownMenuLabel>Sort by</DropdownMenuLabel>
            <DropdownMenuRadioGroup
              value={sort}
              onValueChange={(value) => {
                setSort(value as Sort);
                keep('sort', value);
              }}
            >
              {(Object.keys(SORTS) as Sort[]).map((one) => (
                <DropdownMenuRadioItem key={one} value={one} data-sort={one}>
                  {SORTS[one]}
                </DropdownMenuRadioItem>
              ))}
            </DropdownMenuRadioGroup>
          </DropdownMenuGroup>
          <DropdownMenuSeparator />
          <DropdownMenuCheckboxItem
            checked={advance}
            onCheckedChange={(checked) => {
              setAdvance(checked);
              keep('advance', checked);
            }}
          >
            Go to the next file after rating
          </DropdownMenuCheckboxItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <ToggleGroup
        variant="outline"
        size="sm"
        value={[view]}
        aria-label="One file, or all of them"
        onValueChange={(values: string[]) => {
          if (values[0] === 'grid') toGrid();
          else if (values[0] === 'loupe') setView('loupe');
          (document.activeElement as HTMLElement | null)?.blur();
        }}
      >
        <ToggleGroupItem value="loupe" aria-label="One file at a time" title="One file at a time (G)" data-view="loupe">
          <Image />
          <span className="max-md:hidden">One</span>
        </ToggleGroupItem>
        <ToggleGroupItem value="grid" aria-label="All of them, in a grid" title="All of them, in a grid (G)" data-view="grid">
          <Grid3x3 />
          <span className="max-md:hidden">Grid</span>
        </ToggleGroupItem>
      </ToggleGroup>
      <ExportMenu listing={listing} files={files} selection={subject} loupe={view === 'loupe'} asks={asks} />
      <Tip text="Keys" keys="?" side="bottom">
        <Button variant="ghost" size="icon-sm" aria-label="Keys" onClick={() => setKeys(true)}>
          <CircleHelp />
        </Button>
      </Tip>
    </>
  );

  const nothing = !files.length ? (
    <Empty data-slot="empty-folder">
      <EmptyHeader>
        <EmptyMedia variant="icon">
          <FolderSearch />
        </EmptyMedia>
        <EmptyTitle>No pictures, recordings or videos here</EmptyTitle>
        <EmptyDescription>
          <span className="font-mono text-xs break-all">{listing.folder}</span> has none, in it or in its folders. Start <code>media view</code> on a folder that has.
        </EmptyDescription>
      </EmptyHeader>
    </Empty>
  ) : !visible.length && filters.rated === 'todo' && allRated && active(filters).length === 1 ? (
    <Empty data-slot="empty-all-rated">
      <EmptyHeader>
        <EmptyMedia variant="icon">
          <PartyPopper />
        </EmptyMedia>
        <EmptyTitle>Everything here is rated</EmptyTitle>
        <EmptyDescription>
          All {count(here.length, 'file')}: {count(picks, 'pick')}, {rejects.toLocaleString()} rejected. What is rejected is still in the folder until it is moved to the cutting room floor.
        </EmptyDescription>
      </EmptyHeader>
      <EmptyContent className="flex-row flex-wrap justify-center gap-2">
        <Button size="sm" onClick={() => asks.act({ kind: 'copy', what: picks ? 'picks' : 'stars', files: [] })}>
          Copy picks to a folder…
        </Button>
        {rejects > 0 && (
          <Button size="sm" variant="outline" onClick={() => asks.act({ kind: 'floor', files: null })}>
            Move rejected to the floor…
          </Button>
        )}
        <Button size="sm" variant="ghost" onClick={() => setFilters(NO_FILTERS)}>
          Show everything
        </Button>
      </EmptyContent>
    </Empty>
  ) : !visible.length ? (
    <Empty data-slot="empty-filtered">
      <EmptyHeader>
        <EmptyMedia variant="icon">
          <ListFilter />
        </EmptyMedia>
        <EmptyTitle>Nothing matches these filters</EmptyTitle>
        <EmptyDescription>{count(files.length, 'file')} in all. Turn a filter off to see more.</EmptyDescription>
      </EmptyHeader>
      <EmptyContent>
        <Button size="sm" variant="outline" onClick={() => setFilters(NO_FILTERS)}>
          Clear filters
        </Button>
      </EmptyContent>
    </Empty>
  ) : null;

  const shownStars = span ? spanStars : (file?.stars ?? 0);
  const shownFlag = span ? spanFlag : (file?.flag ?? null);

  return (
    <Frame title={base(listing.folder) || listing.folder} hint={`${listing.folder}\nNotes are written as ${listing.by}, beside each file`} progress={progress} actions={actions}>
      {!hinted && files.length > 0 && (
        <Alert variant="info" data-slot="hint" className="shrink-0">
          <Info />
          <AlertTitle>Rejected files stay in this folder until you move them</AlertTitle>
          <AlertDescription>
            Reject (X) only marks a file. <strong>Export &amp; move</strong>, at the top right, moves what is rejected to the cutting room floor, copies your picks to a folder to hand over, and moves files elsewhere with their notes. Nothing
            is ever deleted.
          </AlertDescription>
          <AlertAction>
            <Button size="xs" variant="outline" onClick={dismissHint} data-slot="hint-dismiss">
              Got it
            </Button>
          </AlertAction>
        </Alert>
      )}
      <FilterChips filters={filters} onChange={setFilters} shown={visible.length} of={files.length} />
      <div className="relative flex min-h-0 flex-1 gap-3">
        <div className="flex min-h-0 min-w-0 flex-1 flex-col gap-2">
          {nothing ? (
            <div className="flex min-h-0 flex-1 items-center justify-center overflow-y-auto rounded-lg border border-dashed">{nothing}</div>
          ) : view === 'loupe' ? (
            file && (
              <Loupe
                key={`${keyOf(file)}:${made}`}
                file={file}
                made={made}
                notes={detail && detail.i === file.i ? detail.notes : []}
                span={span}
                box={box}
                marking={marking}
                onSpan={setSpan}
                onBox={(next, finished) => {
                  setBox(next);
                  if (finished) {
                    setMarking(false);
                    if (next) openPanel('tag');
                  }
                }}
                onMedia={(element) => (media.current = element)}
              />
            )
          ) : (
            <>
              <div className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground" data-slot="grid-bar">
                <span>
                  {count(visible.length, 'file')}
                  {chosen.length > 1 ? ` · ${chosen.length} selected` : ''}
                </span>
                <span className="max-md:hidden">Click to select, Shift or ⌘/Ctrl-click for more. Double-click or Enter opens one.</span>
                <span className="grow" />
                <Button variant="ghost" size="xs" onClick={() => setSelected(new Set(visible.map(keyOf)))} data-slot="select-all">
                  Select all
                </Button>
                <label className="flex items-center gap-2">
                  Size
                  <span className="w-28 shrink-0">
                  <Slider
                    min={110}
                    max={320}
                    step={10}
                    value={size}
                    aria-label="Thumbnail size"
                    onValueChange={(value) => {
                      const next = Array.isArray(value) ? value[0] : value;
                      setSize(next);
                      keep('size', next);
                    }}
                  />
                  </span>
                </label>
              </div>
              <FileContext files={menuOn} listing={listing} asks={asks} className="flex min-h-0 flex-1 flex-col">
                <Grid files={visible} made={made} size={size} current={current} selected={selected} onChoose={choose} onOpen={open} onMenu={menu} onColumns={setColumns} />
              </FileContext>
            </>
          )}
        </div>
        {panel && file && (
          <Details
            key={keyOf(file)}
            detail={detail && detail.i === file.i ? detail : null}
            scope={view === 'loupe' ? scopeSaid : null}
            tagInput={tagInput}
            commentInput={commentInput}
            onTag={(labels) => void addTags(labels)}
            onComment={addComment}
            onTakeBack={(note) => void sayOf('/api/withdraw', { id: note.id })}
            onSeek={(first: Span) => {
              const player = media.current;
              if (!player || first[0] == null) return;
              player.currentTime = first[0];
              if (first[1] != null && first[1] > first[0]) setSpan([first[0], first[1]]);
            }}
            onReadFile={() => void sayOf('/api/metadata', {}).then((told) => told && say.success({ message: 'Read from the file', description: 'What it says of itself is in its notes now.' }))}
            onClose={() => setPanel(false)}
          />
        )}
      </div>

      {view === 'loupe' && file && !nothing && (
        <div className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-2" data-slot="file-bar">
          <div className="flex min-w-0 items-center gap-1">
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <span className="truncate text-sm font-semibold" title={file.name} data-slot="file-name">
                  {base(file.name)}
                </span>
                {file.floor && (
                  <Badge variant="error" size="sm">
                    on the floor
                  </Badge>
                )}
              </div>
              <div className="tabular truncate text-xs text-muted-foreground">
                {(at + 1).toLocaleString()} of {visible.length.toLocaleString()}
                {file.name.includes('/') ? ` · ${file.name.slice(0, file.name.lastIndexOf('/'))}` : ''}
              </div>
            </div>
            <FileMenu file={file} listing={listing} asks={asks} />
          </div>
          <div className="flex items-center gap-3">
            <Stars stars={shownStars} onRate={(stars) => void rate(stars)} />
            <Flags flag={shownFlag} onFlag={(what) => void flag(what)} />
            <span className={cn('w-10 text-xs text-success transition-opacity', saved ? 'opacity-100' : 'opacity-0')} role="status" data-slot="saved">
              {saved ? 'Saved' : ''}
            </span>
          </div>
          {scopeSaid ? (
            <Badge variant="warning" className="gap-1 pe-1" data-slot="scope">
              <span className="tabular">Rating {scopeSaid}</span>
              <button
                type="button"
                aria-label="Back to the whole file"
                title="Back to the whole file (Esc)"
                className="rounded-full p-0.5 outline-none hover:bg-foreground/10 focus-visible:ring-2 focus-visible:ring-ring"
                onClick={() => {
                  setSpan(null);
                  setBox(null);
                }}
              >
                <X className="size-3" />
              </button>
            </Badge>
          ) : (
            file.floor && <span className="text-xs text-muted-foreground">Pick it, or take the Reject off, then bring it back from the floor.</span>
          )}
          <span className="grow" />
          <div className="flex items-center gap-1">
            {file.shown !== 'audio' && (
              <Tip text={marking ? 'Drag on the picture now' : 'Mark a place in the picture, to tag or comment on it'} keys="Shift drag">
                <Button variant={marking ? 'secondary' : 'ghost'} size="icon-sm" aria-label="Mark a place in the picture" aria-pressed={marking} data-slot="mark-place" onClick={() => setMarking((was) => !was)}>
                  <ScanLine />
                </Button>
              </Tip>
            )}
            <Tip text="Tags" keys="T">
              <Button variant="ghost" size="sm" data-slot="tags-button" onClick={() => openPanel('tag')}>
                <Tag />
                {file.tags?.length ? file.tags.length : <span className="max-md:hidden">Tag</span>}
              </Button>
            </Tip>
            <Tip text="Comments" keys="C">
              <Button variant="ghost" size="sm" data-slot="comments-button" onClick={() => openPanel('comment')}>
                <MessageSquare />
                {file.comments ? file.comments : <span className="max-md:hidden">Comment</span>}
              </Button>
            </Tip>
            <Tip text="Tags, comments, what was said and file details" keys="D">
              <Button variant={panel ? 'secondary' : 'ghost'} size="icon-sm" aria-label="Tags, comments and details" aria-pressed={panel} data-slot="details-button" onClick={() => setPanel((was) => !was)}>
                <PanelRight />
              </Button>
            </Tip>
          </div>
        </div>
      )}

      {view === 'grid' && chosen.length > 0 && !nothing && (
        <div className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-2 rounded-lg border bg-card px-3 py-2" data-slot="batch-bar">
          <span className="text-sm font-semibold" data-slot="batch-count">
            {chosen.length === 1 ? base(chosen[0].name) : `${chosen.length.toLocaleString()} selected`}
          </span>
          <Stars stars={common((one) => one.stars || 0, 0)} onRate={(stars) => void rate(stars)} />
          <Flags flag={common<Flag>((one) => one.flag ?? null, null)} onFlag={(what) => void flag(what)} />
          <Popover>
            <PopoverTrigger asChild>
              <Button variant="outline" size="sm" data-slot="batch-tag">
                <Tag />
                Tag…
              </Button>
            </PopoverTrigger>
            <PopoverContent side="top" className="flex w-72 flex-col gap-2">
              <Input
                size="sm"
                autoFocus
                placeholder={`A tag for ${chosen.length === 1 ? 'this file' : `these ${chosen.length}`}, then Enter`}
                aria-label="Tag the selected files"
                value={tagging}
                onChange={(event) => setTagging(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key !== 'Enter' || !tagging.trim()) return;
                  event.preventDefault();
                  const label = tagging.trim();
                  setTagging('');
                  void sayOfAll({ tag: label }, chosen, `tagged “${label}”`);
                }}
              />
              <p className="text-xs text-muted-foreground">Put on each of them, on the whole file.</p>
            </PopoverContent>
          </Popover>
          <span className="grow" />
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="outline" size="sm" data-slot="batch-more">
                <Ellipsis />
                Copy or move…
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" side="top" className="w-72">
              <FileItems files={chosen} listing={listing} asks={asks} />
            </DropdownMenuContent>
          </DropdownMenu>
          {chosen.length > 1 && (
            <Button variant="ghost" size="sm" onClick={() => setSelected(new Set(file ? [keyOf(file)] : []))}>
              Deselect
            </Button>
          )}
        </div>
      )}

      {view === 'loupe' && visible.length > 0 && (
        <FileContext files={menuOn} listing={listing} asks={asks} className="shrink-0 border-t">
          <Filmstrip files={visible} made={made} current={current} onShow={show} onMenu={menu} />
        </FileContext>
      )}

      <Keys open={keys} onOpenChange={setKeys} groups={KEYS} />
      {action && (
        <ActionCard
          action={action}
          all={files}
          listing={listing}
          onClose={() => setAction(null)}
          onDone={(told) => {
            setAction(null);
            void load();
            resultToast({
              message: told.message,
              description: told.description,
              problems: told.problems,
              manager: listing.manager,
              reveal: told.reveal ? () => void post('/api/reveal', told.reveal).catch(refused) : undefined,
              undo: told.undo ? () => void undo(told.undo!) : undefined,
            });
          }}
        />
      )}
    </Frame>
  );
}
