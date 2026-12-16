import { Badge } from '@constructive-io/ui/badge';
import { Button } from '@constructive-io/ui/button';
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@constructive-io/ui/dropdown-menu';
import { Input } from '@constructive-io/ui/input';
import { Popover, PopoverContent, PopoverTrigger } from '@constructive-io/ui/popover';
import { Slider } from '@constructive-io/ui/slider';
import { ToggleGroup, ToggleGroupItem } from '@constructive-io/ui/toggle-group';
import { ArrowDownUp, Check, Ellipsis, FolderSearch, Grid3x3, Image, ListFilter, MessageSquare, PanelRight, PartyPopper, ScanLine, Star, Tag, X } from 'lucide-react';
import { type MouseEvent, useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { Blank } from '../shared/Blank';
import { Filmstrip, STRIP_TALL } from '../shared/Filmstrip';
import { Failed, Frame, Loading } from '../shared/Frame';
import { Coach, useCoach } from '../shared/Coach';
import { type KeyGroup, Keys } from '../shared/Keys';
import { useStamp } from '../shared/Stamp';
import { preloadOnly } from '../shared/preload';
import { ProgressLine } from '../shared/ProgressLine';
import { Stars } from '../shared/Stars';
import { Tip } from '../shared/Tip';
import { dismissToasts, refused, resultToast, say, useUndoKey } from '../shared/toasts';
import { count } from '../shared/words';
import { get, post, said } from '../shared/api';
import { held, overlaid, typing } from '../shared/pressed';
import { cn } from '../shared/cn';
import { Details } from './Details';
import { ActionCard } from './Dialogs';
import { FilterButton, FilterChips, active } from './Filters';
import { Grid } from './Grid';
import { type Box, Loupe } from './Loupe';
import { type Asks, ExportMenu, FileContext, FileItems, FileMenu } from './Menus';
import { stretchSaid } from './Timeline';
import { Flags, Thumb } from './bits';
import { type Action, type Detail, type FileRow, type Filters, type Flag, type Listing, NO_FILTERS, type Note, type Sort, type Span, type Whole, base, keyOf, passes, rated, sorted } from './types';

const KEYS: KeyGroup[] = [
  {
    title: 'Going through the files',
    keys: [
      {
        keys: ['←', '→'],
        does: 'The file before, the file after',
        each: [
          { keys: ['←'], does: 'The file before' },
          { keys: ['→'], does: 'The file after' },
        ],
      },
      { keys: ['N'], does: 'The next file with nothing said of it yet' },
      {
        keys: ['Home', 'End'],
        does: 'The first file, the last',
        each: [
          { keys: ['Home'], does: 'The first file' },
          { keys: ['End'], does: 'The last file' },
        ],
      },
      { keys: ['Space'], does: 'Play or pause' },
      { keys: ['G'], does: 'The grid, or back to one file' },
      { keys: ['Enter'], does: 'Open the file chosen in the grid' },
      { keys: ['Esc'], does: 'Let go of a mark, or close what is open', quiet: true },
      { keys: ['F'], does: 'Filters' },
    ],
  },
  {
    title: 'Rating',
    keys: [
      { keys: ['1', '–', '5'], does: 'Stars', each: [1, 2, 3, 4, 5].map((n) => ({ keys: [String(n)], does: `${n} star${n > 1 ? 's' : ''}` })) },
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
    ],
  },
  {
    title: 'Everything',
    keys: [
      { keys: ['⌘ / Ctrl', 'Z'], does: 'Undo the last move of files' },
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

export function App() {
  const [listing, setListing] = useState<Listing | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [view, setView] = useState<'loupe' | 'grid'>('loupe');
  const [filters, setFiltersTo] = useState<Filters>(NO_FILTERS);
  const [sort, setSort] = useState<Sort>(() => kept('sort', 'name'));
  const [size, setSize] = useState<number>(() => kept('size', 180));
  const [advance, setAdvance] = useState<boolean>(() => kept('advance', false));
  // The first reject on this browser is explained where it was made; after that it is known.
  const [coach, dismissCoach] = useCoach('view-reject');
  const [rejectedHere, setRejectedHere] = useState(false);
  const [mark, stamp] = useStamp();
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

  /**
   * What was just said of a file is shown at once, before the engine has answered: the key is felt when it is
   * pressed. The file is kept in sight whatever the filters say, as when the engine's answer is taken.
   */
  const showNow = useCallback((of: FileRow, change: Partial<Whole>) => {
    setListing((was) => {
      if (!was || !was.files[of.i]) return was;
      const next = [...was.files];
      next[of.i] = { ...next[of.i], ...change };
      return { ...was, files: next };
    });
    setStay((was) => new Set(was).add(keyOf(of)));
  }, []);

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
    // Shown at once, and stamped on the picture; taken back if the engine refuses it.
    const before = on.stars ?? 0;
    showNow(on, { stars });
    stamp('plain', stars ? <span className="flex gap-0.5">{Array.from({ length: stars }, (_, n) => <Star key={n} className="fill-warning text-warning" />)}</span> : 'No stars');
    const told = await sayOf('/api/rate', { stars }, on);
    if (!told) return showNow(on, { stars: before });
    if (stars && advance && keyOf(on) === current) step(1);
  };
  const flag = async (what: Flag) => {
    if (view === 'grid') return sayOfAll({ flag: what }, chosen, what === 'pick' ? 'picked' : what === 'reject' ? 'rejected' : 'neither picked nor rejected');
    if (!file) return;
    const on = file;
    if (span) {
      const standing = onSpan('moment');
      return void (!what && standing ? sayOf('/api/withdraw', { id: standing.id }) : sayOf('/api/flag', { flag: what, when: span }));
    }
    const before = on.flag ?? null;
    showNow(on, { flag: what });
    if (what === 'pick') stamp('good', 'Picked', <Check strokeWidth={3} />);
    else if (what === 'reject') stamp('bad', 'Rejected', <X strokeWidth={3} />);
    else stamp('plain', before === 'reject' ? 'Not rejected' : 'Not picked');
    if (what === 'reject') setRejectedHere(true);
    const told = await sayOf('/api/flag', { flag: what }, on);
    if (!told) return showNow(on, { flag: before });
    if (what && advance && keyOf(on) === current) step(1);
  };

  /** On to the next file nothing is said of yet, from the one shown, and round to the start. */
  const nextToDo = () => {
    const from = at < 0 ? -1 : at;
    const todo = (one: FileRow) => !rated(one) && !one.floor;
    const found = visible.slice(from + 1).find(todo) ?? visible.slice(0, Math.max(from, 0)).find(todo);
    if (found) show(found);
    else say.info({ message: file && todo(file) ? 'This is the last one with nothing said of it' : 'Everything shown has a rating' });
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

  const markAt = (which: 'in' | 'out') => {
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

  const asksNow = useRef<Asks | null>(null);
  asksNow.current = asks;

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

  // The pictures either side of the one shown are made ready, so an arrow key shows them at once.
  useEffect(() => {
    if (view !== 'loupe' || at < 0) return;
    const wanted = [visible[at + 1], visible[at + 2], visible[at - 1]]
      .filter((one): one is FileRow => !!one && (one.shown === 'image' || one.shown === 'preview'))
      .map((one) => (one.shown === 'image' ? `/media?i=${one.i}&v=${made}` : `/preview?i=${one.i}&v=${made}`));
    const timer = window.setTimeout(() => preloadOnly(wanted), 60); // not for every file flown past with the key held
    return () => window.clearTimeout(timer);
  }, [view, at, visible, made]);

  // The last file rated: said once, with what comes next.
  const wasToGo = useRef<number | null>(null);
  useEffect(() => {
    if (!listing) return;
    if (wasToGo.current != null && wasToGo.current > 0 && togo === 0 && here.length > 0) {
      const picked = here.filter((one) => one.flag === 'pick').length;
      const rejected = here.filter((one) => one.flag === 'reject').length;
      say.success({
        message: 'Everything here is rated',
        description: `${count(picked, 'pick')}, ${rejected.toLocaleString()} rejected. Export & move copies the picks to hand over and moves what is rejected to the cutting room floor.`,
        action: picked ? { label: 'Copy picks…', onClick: () => asksNow.current?.act({ kind: 'copy', what: 'picks', files: [] }) } : undefined,
      });
    }
    wasToGo.current = togo;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [togo, listing]);

  // The keys. What is typed into a field is the field's; while a card or a menu is open, the keys are its.
  const coaching = coach && rejectedHere;
  const handlers = useRef({ step, show, rate, flag, toggleFlag, mark: markAt, toGrid, open, openPanel, choose, nextToDo, dismissCoach });
  handlers.current = { step, show, rate, flag, toggleFlag, mark: markAt, toGrid, open, openPanel, choose, nextToDo, dismissCoach };
  const now = useRef({ view, visible, at, span, box, marking, selected, file, panel, coaching });
  now.current = { view, visible, at, span, box, marking, selected, file, panel, coaching };
  useEffect(() => {
    const pressed = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement;
      if (typing(target) || overlaid()) return;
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
        } else if (on.coaching) h.dismissCoach();
        else if (on.view === 'grid' && on.selected.size > 1) setSelected(new Set(on.file ? [keyOf(on.file)] : []));
        else if (on.panel) setPanel(false);
        return; // Esc never leaves the view: G does
      }
      const player = media.current;
      if ((key === 'Home' || key === 'End') && on.visible.length) {
        const to = on.visible[key === 'Home' ? 0 : on.visible.length - 1];
        if (on.view === 'loupe') h.show(to);
        else h.choose(to, event.shiftKey ? 'range' : 'one');
      } else if (key.startsWith('Arrow')) {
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
      else if (key === 'n' && on.view === 'loupe') h.nextToDo();
      else if (key === 'g') on.view === 'grid' ? on.file && h.open(on.file) : h.toGrid();
      else if (key === 'Enter' && on.view === 'grid' && on.file && !held(event)) h.open(on.file);
      else if (key === 'f') setFiltering(true);
      else if (key === 'd') setPanel((was) => !was);
      else if (key === 't' && on.view === 'loupe') h.openPanel('tag');
      else if (key === 'c' && on.view === 'loupe') h.openPanel('comment');
      else if (key === ' ' && player && on.view === 'loupe' && !held(event)) player.paused ? void player.play().catch(() => undefined) : player.pause();
      else if ((key === 'i' || key === 'o') && on.view === 'loupe') h.mark(key === 'i' ? 'in' : 'out');
      else if (key === 'm' && player) player.muted = !player.muted;
      else return;
      event.preventDefault();
    };
    window.addEventListener('keydown', pressed);
    return () => window.removeEventListener('keydown', pressed);
  }, []);

  // A button clicked with the pointer does not keep the keys (the shared frame sees to it): Space plays.
  useUndoKey();

  if (!listing)
    return (
      <Frame title="Media view" serves="media view">
        {problem ? <Failed onRetry={() => void load()}>{problem}</Failed> : <Loading>Reading the folder</Loading>}
      </Frame>
    );

  const onFloor = files.length - here.length;
  const allRated = here.length > 0 && togo === 0;
  const picks = here.filter((one) => one.flag === 'pick').length;
  const rejects = here.filter((one) => one.flag === 'reject').length;
  const common = <T,>(read: (one: FileRow) => T, none: T): T => (chosen.length && chosen.every((one) => read(one) === read(chosen[0])) ? read(chosen[0]) : none);

  const progress = here.length > 0 && (
    <ProgressLine value={done} max={here.length} label="How much of the folder is rated" said={`${done.toLocaleString()} of ${here.length.toLocaleString()} rated`}>
      {allRated ? (
        <Badge variant="success" data-slot="all-rated">
          All rated
        </Badge>
      ) : (
        <Tip text="Show only what has no stars and no pick or reject yet" side="bottom">
          <Button variant="link" size="sm" className="tabular h-auto px-0 max-md:hidden" data-slot="to-go" onClick={() => setFilters({ ...NO_FILTERS, rated: 'todo' })}>
            <span key={togo} className="tick">
              {togo.toLocaleString()} to go
            </span>
          </Button>
        </Tip>
      )}
      {onFloor > 0 && (
        <Tip text="Files of this folder that were moved to the cutting room floor. Click to see them" side="bottom">
          <button
            type="button"
            className="whitespace-nowrap text-xs text-muted-foreground underline-offset-2 rounded-sm outline-none hover:underline focus-visible:underline focus-visible:ring-2 focus-visible:ring-ring max-lg:hidden"
            onClick={() => setFilters({ ...NO_FILTERS, place: 'floor' })}
          >
            {onFloor.toLocaleString()} on the floor
          </button>
        </Tip>
      )}
    </ProgressLine>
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
        <Tip text="One file at a time" keys="G" side="bottom">
          <ToggleGroupItem value="loupe" aria-label="One file at a time" data-view="loupe">
            <Image />
            <span className="max-md:hidden">One</span>
          </ToggleGroupItem>
        </Tip>
        <Tip text="All of them, in a grid" keys="G" side="bottom">
          <ToggleGroupItem value="grid" aria-label="All of them, in a grid" data-view="grid">
            <Grid3x3 />
            <span className="max-md:hidden">Grid</span>
          </ToggleGroupItem>
        </Tip>
      </ToggleGroup>
      <ExportMenu listing={listing} files={files} selection={subject} loupe={view === 'loupe'} asks={asks} primary={allRated} />
    </>
  );

  // Everything the page can do, for ⌘K: its keys, and what is otherwise in the header's menus.
  const commands: KeyGroup[] = [
    ...KEYS,
    {
      title: 'Show',
      keys: [
        { keys: [], does: `Only what is still to go (${togo.toLocaleString()})`, run: () => setFilters({ ...NO_FILTERS, rated: 'todo' }) },
        { keys: [], does: 'Only picks', run: () => setFilters({ ...NO_FILTERS, flag: 'pick' }) },
        { keys: [], does: 'Only what is rejected', run: () => setFilters({ ...NO_FILTERS, flag: 'reject' }) },
        { keys: [], does: 'What is on the cutting room floor', run: () => setFilters({ ...NO_FILTERS, place: 'floor' }) },
        { keys: [], does: 'Everything: clear the filters', run: () => setFilters(NO_FILTERS) },
        ...(Object.keys(SORTS) as Sort[]).map((one) => ({
          keys: [],
          does: `Sort by ${SORTS[one].toLowerCase()}`,
          run: () => {
            setSort(one);
            keep('sort', one);
          },
        })),
        {
          keys: [],
          does: advance ? 'Stay on a file after rating it' : 'Go to the next file after rating',
          run: () => {
            setAdvance(!advance);
            keep('advance', !advance);
          },
        },
      ],
    },
    {
      title: 'Export and move',
      keys: [
        { keys: [], does: 'Copy picks to a folder…', run: () => asks.act({ kind: 'copy', what: picks ? 'picks' : 'stars', files: subject.filter((one) => !one.floor) }) },
        ...(subject.some((one) => !one.floor)
          ? [
              { keys: [], does: view === 'loupe' ? 'Move this file to a folder…' : 'Move the selected files to a folder…', run: () => asks.act({ kind: 'move', files: subject.filter((one) => !one.floor) }) },
              { keys: [], does: view === 'loupe' ? 'Move this file to the cutting room floor…' : 'Move the selected files to the cutting room floor…', run: () => asks.act({ kind: 'floor', files: subject.filter((one) => !one.floor) }) },
            ]
          : []),
        { keys: [], does: 'Move everything rejected to the cutting room floor…', run: () => asks.act({ kind: 'floor', files: null }) },
        { keys: [], does: 'Bring files back from the cutting room floor…', run: () => asks.act({ kind: 'back', files: null }) },
        { keys: [], does: `Show this folder in ${listing.manager}`, run: () => asks.reveal({ what: 'folder' }) },
        { keys: [], does: 'Copy the folder’s path', run: () => void asks.copyPath(null) },
      ],
    },
  ];

  const nothing = !files.length ? (
    <Blank slot="empty-folder" icon={<FolderSearch />} title="No pictures, recordings or videos here">
      <span className="font-mono text-xs break-all">{listing.folder}</span> has none, in it or in its folders. Start <code>media view</code> on a folder that has.
    </Blank>
  ) : !visible.length && filters.rated === 'todo' && allRated && active(filters).length === 1 ? (
    <Blank
      slot="empty-all-rated"
      icon={<PartyPopper />}
      title="Everything here is rated"
      actions={
        <>
          <Button
            size="sm"
            onClick={() =>
              asks.act({
                kind: 'copy',
                what: picks ? 'picks' : 'stars',
                files: [],
              })
            }
          >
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
        </>
      }
    >
      All {count(here.length, 'file')}: {count(picks, 'pick')}, {rejects.toLocaleString()} rejected. What is rejected is still in the folder until it is moved to the cutting room floor.
    </Blank>
  ) : !visible.length ? (
    <Blank
      slot="empty-filtered"
      icon={<ListFilter />}
      title="Nothing matches these filters"
      actions={
        <Button size="sm" variant="outline" onClick={() => setFilters(NO_FILTERS)}>
          Clear filters
        </Button>
      }
    >
      {count(files.length, 'file')} in all. Turn a filter off to see more.
    </Blank>
  ) : null;

  const shownStars = span ? spanStars : (file?.stars ?? 0);
  const shownFlag = span ? spanFlag : (file?.flag ?? null);

  return (
    <Frame
      title={base(listing.folder) || listing.folder}
      hint={`${listing.folder}\nNotes are written as ${listing.by}, beside each file`}
      progress={progress}
      actions={actions}
      onKeys={() => setKeys(true)}
      commands={commands}
      serves="media view"
    >
      <FilterChips filters={filters} onChange={setFilters} shown={visible.length} of={files.length} />
      <div className="relative flex min-h-0 flex-1 gap-3">
        <div className="flex min-h-0 min-w-0 flex-1 flex-col gap-2">
          {nothing ? (
            nothing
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
                over={mark}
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
            <Coach
              show={coaching}
              onDismiss={dismissCoach}
              align="end"
              title="Rejected only marks it: the file is still in this folder"
              text={
                <>
                  <strong className="font-medium text-foreground">Export &amp; move</strong> sends what is rejected to the cutting room floor, and it can be brought back. Nothing is ever deleted. X again takes the reject off.
                </>
              }
            >
              <Flags flag={shownFlag} onFlag={(what) => void flag(what)} />
            </Coach>
            <span className={cn('w-10 text-xs text-success transition-opacity', saved ? 'opacity-100' : 'opacity-0')} role="status" data-slot="saved">
              {saved ? 'Saved' : ''}
            </span>
          </div>
          {scopeSaid ? (
            <Badge variant="warning" className="gap-1 pe-1" data-slot="scope">
              <span className="tabular">Rating {scopeSaid}</span>
              <Tip text="Back to the whole file" keys="Esc">
                <button
                  type="button"
                  aria-label="Back to the whole file"

                  className="rounded-full p-0.5 outline-none hover:bg-foreground/10 focus-visible:ring-2 focus-visible:ring-ring"
                  onClick={() => {
                    setSpan(null);
                    setBox(null);
                  }}
                >
                  <X className="size-3" />
                </button>
              </Tip>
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
        <FileContext files={menuOn} listing={listing} asks={asks} className="shrink-0">
          <Filmstrip
            label="Files"
            count={visible.length}
            current={at}
            width={Math.round((STRIP_TALL * 4) / 3)}
            onShow={(index) => show(visible[index])}
            onMenu={(index, event) => menu(visible[index], event)}
            name={(index) => base(visible[index].name)}
            title={(index) => visible[index].name}
            attrs={(index) => ({ 'data-file': keyOf(visible[index]) })}
            tile={(index, shown) => <Thumb file={visible[index]} made={made} current={shown} />}
          />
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
