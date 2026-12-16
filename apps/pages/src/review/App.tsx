import { Button } from '@constructive-io/ui/button';
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@constructive-io/ui/dropdown-menu';
import { Sheet, SheetContent, SheetDescription, SheetTitle } from '@constructive-io/ui/sheet';
import { Spinner } from '@constructive-io/ui/spinner';
import { ToggleGroup, ToggleGroupItem } from '@constructive-io/ui/toggle-group';
import {
  ChartNoAxesColumn,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ClipboardCopy,
  Columns2,
  Ellipsis,
  History,
  Layers,
  PanelRight,
  PartyPopper,
  Pencil,
  Scissors,
  Settings2,
  Shuffle,
  SquareTerminal,
  Star,
} from 'lucide-react';
import { type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { Blank } from '../shared/Blank';
import { Failed, Frame, Loading } from '../shared/Frame';
import { type KeyGroup, Keys } from '../shared/Keys';
import { ProgressLine } from '../shared/ProgressLine';
import { Tip } from '../shared/Tip';
import { get, post, said as words } from '../shared/api';
import { useNarrow } from '../shared/narrow';
import { held } from '../shared/pressed';
import { cn } from '../shared/cn';
import { refused, say as toast } from '../shared/toasts';
import { count } from '../shared/words';
import { Choices, Verdicts, With, Wrong } from './Answer';
import { Details, Headline } from './Details';
import { Numbers } from './Numbers';
import { type Aim, Player, type PlayerHandle } from './Player';
import { Queue } from './Queue';
import { Reasons } from './Reasons';
import { type Chose, type Correction, type Cut, type Draft, type Fix, type Item, MODES, type Mode, type Review, VERDICTS, type Verdict, isPair } from './types';

const KEYS = (pairs: boolean): KeyGroup[] => [
  {
    title: pairs ? 'Answering a pair' : 'Answering a cut',
    keys: pairs
      ? [
          { keys: ['A'], does: 'A is better' },
          { keys: ['B'], does: 'B is better' },
          { keys: ['S'], does: 'The same' },
          { keys: ['W'], does: 'Why: one reason' },
          { keys: ['N'], does: 'A note (Enter keeps it)' },
        ]
      : [
          { keys: ['K'], does: 'Keep' },
          { keys: ['M'], does: 'Maybe' },
          { keys: ['X'], does: 'Kill' },
          { keys: ['1', '–', '5'], does: 'Stars (0 takes them back)', each: [...[1, 2, 3, 4, 5].map((n) => ({ keys: [String(n)], does: `${n} star${n > 1 ? 's' : ''}` })), { keys: ['0'], does: 'No stars' }] },
          { keys: ['W'], does: 'Why: one reason' },
          { keys: ['N'], does: 'A note (Enter keeps it)' },
        ],
  },
  {
    title: 'Playing',
    keys: [
      { keys: ['Space'], does: 'Play or pause' },
      { keys: ['R'], does: 'From the start' },
      { keys: ['Shift', '←'], does: 'Back two seconds', press: 'Shift+ArrowLeft' },
      { keys: ['Shift', '→'], does: 'On two seconds', press: 'Shift+ArrowRight' },
    ],
  },
  {
    title: 'Going through them',
    keys: [
      { keys: ['←', 'J'], does: 'The one before', press: 'ArrowLeft' },
      { keys: ['→', 'L'], does: 'The next one', press: 'ArrowRight' },
      { keys: ['U'], does: 'The next one not answered yet' },
      { keys: ['Home'], does: 'The first' },
      { keys: ['End'], does: 'The last' },
    ],
  },
  {
    title: 'Everything else',
    keys: [
      ...(pairs ? [] : [{ keys: ['H'], does: 'Wrong here, at this moment' }]),
      { keys: ['E'], does: 'Edit the cut in the cut editor' },
      { keys: ['D'], does: 'Show or hide the details' },
      { keys: ['Esc'], does: 'Leave what is open', quiet: true },
      { keys: ['?'], does: 'These keys' },
    ],
  },
];

const MODE_ICONS: Record<Mode, ReactNode> = { sample: <Shuffle />, all: <Layers />, pairs: <Columns2 />, judged: <History /> };
const NO_DRAFT: Draft = { stars: null, reason: null, note: '' };

/** Something the page remembers on this machine between visits. */
function useKept<T extends string | number | boolean>(name: string, first: T): [T, (value: T) => void] {
  const [value, setValue] = useState<T>(() => {
    try {
      const kept = localStorage.getItem(`review.${name}`);
      return kept == null ? first : (JSON.parse(kept) as T);
    } catch {
      return first;
    }
  });
  const keep = useCallback(
    (next: T) => {
      setValue(next);
      try {
        localStorage.setItem(`review.${name}`, JSON.stringify(next));
      } catch {
        /* nowhere to keep it: it holds until the page is closed */
      }
    },
    [name],
  );
  return [value, keep];
}

/** Take the focus off a button that was just pressed: the next Space is for the player, never the same answer
 * given to the next cut. */
const letGo = () => {
  const on = document.activeElement;
  if (on instanceof HTMLElement && on.tagName === 'BUTTON' && !on.closest('[role="dialog"], [role="menu"]')) on.blur();
};

const keyOf = (item: Item): string => (isPair(item) ? `${item.a.id}+${item.b.id}` : item.id);
const answered = (item: Item): boolean => (isPair(item) ? !!item.said : !!item.said);
const draftOf = (item: Item): Draft => {
  const last = item.said;
  if (!last) return NO_DRAFT;
  return { stars: 'stars' in last ? last.stars : null, reason: last.reason, note: last.note ?? '' };
};

/** What was said of a cut, over its picture. */
function Stamp({ cut }: { cut: Cut }) {
  const last = cut.said;
  if (!last) return null;
  const tone = last.verdict === 'keep' ? 'bg-success text-white' : last.verdict === 'maybe' ? 'bg-warning text-black' : 'bg-destructive text-white';
  return (
    <div className={cn('flex max-w-64 items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold shadow-lg', tone)} data-slot="stamp" data-verdict={last.verdict}>
      {VERDICTS[last.verdict].done}
      {last.stars ? (
        <span className="flex items-center gap-0.5">
          {last.stars}
          <Star className="size-3 fill-current" />
        </span>
      ) : null}
      {last.reason && <span className="truncate font-normal opacity-90">· {last.reason}</span>}
    </div>
  );
}

export function App() {
  const [review, setReview] = useState<Review | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [at, setAt] = useState(0);
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [busy, setBusy] = useState(false);
  const [switching, setSwitching] = useState(false);
  const [here, setHere] = useState<Set<string>>(new Set());
  const [open, setOpen] = useState<'reason' | 'note' | null>(null);
  const [wrong, setWrong] = useState<{ t: number | null } | null>(null);
  const [aiming, setAiming] = useState<Aim | null>(null);
  const [keys, setKeys] = useState(false);
  const [numbers, setNumbers] = useState(false);
  const [reasons, setReasons] = useState(false);
  const [side, setSide] = useState<'a' | 'b'>('a');
  const [panel, setPanel] = useKept<boolean>('details', true);
  // On a phone the details are a sheet over the cut, closed until asked for.
  const narrow = useNarrow();
  const [sheet, setSheet] = useState(false);
  const [advance, setAdvance] = useKept<boolean>('advance', true);
  const [autoplay, setAutoplay] = useKept<boolean>('autoplay', true);
  const [speed, setSpeed] = useKept<number>('speed', 1);
  const [muted, setMuted] = useKept<boolean>('muted', false);

  /** How many times the page has changed what it shows by its own doing: what was asked for before is stale. */
  const changes = useRef(0);
  const player = useRef<PlayerHandle>(null);
  const second = useRef<PlayerHandle>(null);

  const items = review?.items ?? [];
  const item = items[at] as Item | undefined;
  const pairs = review?.mode === 'pairs';
  const cut = item && !isPair(item) ? item : null;
  const pair = item && isPair(item) ? item : null;
  const draft = item ? (drafts[keyOf(item)] ?? draftOf(item)) : NO_DRAFT;
  const done = useMemo(() => items.filter(answered).length, [items]);

  const take = useCallback((told: Review) => {
    changes.current += 1;
    setReview(told);
    setDrafts({});
    setOpen(null);
    setAiming(null);
    setProblem(null);
    const first = told.mode === 'judged' ? 0 : told.items.findIndex((one) => !answered(one));
    setAt(first < 0 ? told.items.length : first);
  }, []);

  useEffect(() => {
    get<Review>('/api/review')
      .then(take)
      .catch((error) => setProblem(words(error)));
  }, [take]);
  useEffect(() => {
    if (review) document.title = `Review: ${review.run}`;
  }, [review]);

  // Come back to, the page asks again: a cut made again in the meantime, or answered from another window,
  // is shown as it is now. The place and what is held for an answer are kept.
  const mode = review?.mode;
  useEffect(() => {
    if (!mode) return;
    const back = () => {
      if (document.visibilityState !== 'visible') return;
      const asked = changes.current;
      get<Review>('/api/review', { mode })
        .then((told) =>
          setReview((was) => {
            // Something was said here while it was asked: what the page has is newer.
            if (asked !== changes.current) return was;
            if (!was || was.mode !== told.mode || was.items.length !== told.items.length || was.items.some((one, n) => keyOf(one) !== keyOf(told.items[n]))) return was;
            return JSON.stringify(was) === JSON.stringify(told) ? was : told;
          }),
        )
        .catch(() => {
          /* the engine was stopped: the page stays as it is */
        });
    };
    window.addEventListener('focus', back);
    document.addEventListener('visibilitychange', back);
    return () => {
      window.removeEventListener('focus', back);
      document.removeEventListener('visibilitychange', back);
    };
  }, [mode]);

  const show = async (mode: Mode, again = false) => {
    setSwitching(true);
    try {
      take(again ? await post<Review>('/api/draw', { mode }) : await get<Review>('/api/review', { mode }));
    } catch (error) {
      refused(error, 'That could not be shown');
    } finally {
      setSwitching(false);
    }
  };

  const go = useCallback(
    (to: number) => {
      letGo();
      setAt(Math.max(0, Math.min(items.length, to)));
      setOpen(null);
      setWrong(null);
      setAiming(null);
      setSide('a');
    },
    [items.length],
  );

  /** Change one cut wherever it is shown: alone, or as one of a pair. */
  const patch = (id: string, change: (cut: Cut) => Cut) => {
    changes.current += 1;
    setReview((was) =>
      was && {
        ...was,
        items: was.items.map((one) => (isPair(one) ? (one.a.id === id || one.b.id === id ? { ...one, a: one.a.id === id ? change(one.a) : one.a, b: one.b.id === id ? change(one.b) : one.b } : one) : one.id === id ? change(one) : one)),
      },
    );
  };

  /** An answer to the cut shown, kept by the engine. `stay` keeps the page on it (what goes with an answer was changed). */
  const answer = async (verdict: Verdict, given: Draft = draft, stay = false) => {
    if (!cut || busy) return;
    setBusy(true);
    try {
      const told = await post<{ judged: number; at: string; notes?: string }>('/api/verdict', { cut: cut.id, verdict, stars: given.stars, reason: given.reason, note: given.note || null });
      patch(cut.id, (one) => ({ ...one, said: { verdict, stars: given.stars, reason: given.reason, note: given.note || null, at: told.at } }));
      setReview((was) => was && { ...was, judged: told.judged, left: Math.max(was.cuts - told.judged, 0) });
      setHere((was) => new Set(was).add(cut.id));
      if (told.notes) toast.warning({ message: 'Kept, but not written in the cut’s notes', description: told.notes.replace(/^not noted: /, '') });
      if (!stay && advance) go(at + 1);
      else letGo();
    } catch (error) {
      refused(error, 'That answer was not kept');
    } finally {
      setBusy(false);
    }
  };
  const choose = async (chose: Chose, given: Draft = draft, stay = false) => {
    if (!pair || busy) return;
    setBusy(true);
    try {
      const told = await post<{ at: string; notes?: string }>('/api/verdict', { pair: [pair.a.id, pair.b.id], chose, reason: given.reason, note: given.note || null });
      const key = keyOf(pair);
      changes.current += 1;
      setReview((was) => was && { ...was, items: was.items.map((one) => (isPair(one) && keyOf(one) === key ? { ...one, said: { chose, reason: given.reason, note: given.note || null, at: told.at } } : one)) });
      setHere((was) => new Set(was).add(key));
      if (told.notes) toast.warning({ message: 'Kept, but not written in the cuts’ notes', description: told.notes.replace(/^not noted: /, '') });
      if (!stay && advance) go(at + 1);
    } catch (error) {
      refused(error, 'That answer was not kept');
    } finally {
      setBusy(false);
    }
  };
  /** Stars, a reason or a note changed: held until the answer, or kept at once when there is one already. */
  const change = (partial: Partial<Draft>) => {
    if (!item) return;
    const next = { ...draft, ...partial };
    setDrafts((was) => ({ ...was, [keyOf(item)]: next }));
    if (cut?.said) void answer(cut.said.verdict, next, true);
    else if (pair?.said?.chose) void choose(pair.said.chose, next, true);
  };

  const takeBack = async (id: string, one: { id: string; said: string }) => {
    try {
      const told = await post<{ corrections: Correction[] }>('/api/withdraw', { cut: id, id: one.id });
      patch(id, (was) => ({ ...was, corrections: told.corrections }));
      toast.info({ message: `Taken back: ${one.said}`, description: 'Withdrawn from the cut, and from its footage.' });
    } catch (error) {
      refused(error, 'That was not taken back');
    }
  };
  const correct = async (body: { what: Fix; t: number | null; should?: string | null; point?: [number, number] }) => {
    if (!cut) return;
    const id = cut.id;
    try {
      const told = await post<{ said: string; copies: number; id: string; corrections: Correction[] }>('/api/correction', { cut: id, ...body });
      patch(id, (was) => ({ ...was, corrections: told.corrections }));
      toast.success({
        message: `Noted: ${told.said}`,
        description: told.copies ? `On this cut, and carried back to its footage (${count(told.copies, 'note')}).` : 'On this cut.',
        action: {
          label: 'Take it back',
          onClick: () => void takeBack(id, { id: told.id, said: told.said }),
        },
      });
    } catch (error) {
      refused(error, 'That was not noted');
    }
  };

  const copy = (text: string, what: string) => {
    const shown = () => toast.info({ message: what, description: text });
    if (!navigator.clipboard) return shown();
    navigator.clipboard.writeText(text).then(() => toast.success({ message: `${what}: copied`, description: text }), shown);
  };
  const edit = async (which: Cut | null) => {
    if (!which || !review?.here || !which.script) return;
    // Opened at once, while the click still counts as one, and sent on when the editor is up.
    const tab = window.open('', '_blank');
    try {
      const told = await post<{ address: string }>('/api/edit', { cut: which.id });
      if (tab) {
        tab.opener = null;
        tab.location.href = told.address;
      } else toast.info({ message: 'The cut editor is open', description: told.address });
    } catch (error) {
      tab?.close();
      refused(error, 'The cut editor could not be opened');
    }
  };

  const focus = pair ? pair[side] : cut;
  // On a small window the picture and the details scroll together: another cut starts at its picture.
  const work = useRef<HTMLDivElement>(null);
  const shownKey = item ? keyOf(item) : '';
  useEffect(() => {
    work.current?.scrollTo({ top: 0 });
  }, [shownKey]);

  // The keys. What is typed into a field is the field's.
  const handlers = useRef({ answer, choose, change, go, edit });
  handlers.current = { answer, choose, change, go, edit };
  const state = useRef({ at, cut, pair, draft, focus, items, panel, wrong, narrow });
  state.current = { at, cut, pair, draft, focus, items, panel, wrong, narrow };
  useEffect(() => {
    const pressed = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement;
      if (/INPUT|TEXTAREA|SELECT/.test(target.tagName) || target.isContentEditable) return;
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (event.key === '?') return setKeys(true);
      // Something is open over the page, and not on its way out: the keys are its own.
      if (document.querySelector(['dialog', 'menu', 'alertdialog'].map((role) => `[role="${role}"]:not([data-ending-style]):not([data-closed])`).join(', '))) return;
      const now = state.current;
      const h = handlers.current;
      const key = event.key.length === 1 ? event.key.toLowerCase() : event.key;
      const on = now.pair && second.current?.playing() ? second.current : player.current;
      if (key === 'ArrowLeft' || key === 'ArrowRight') {
        event.preventDefault();
        if (event.shiftKey) on?.seek(key === 'ArrowLeft' ? -2 : 2);
        else h.go(now.at + (key === 'ArrowLeft' ? -1 : 1));
      } else if (key === 'j') h.go(now.at - 1);
      else if (key === 'l') h.go(now.at + 1);
      else if (key === 'u') {
        const open = [...now.items.slice(now.at + 1), ...now.items.slice(0, Math.max(now.at, 0))].find((one) => !answered(one));
        if (open) h.go(now.items.indexOf(open));
        else toast.info({ message: 'Every one of these has an answer' });
      } else if (key === 'Home') h.go(0);
      else if (key === 'End') h.go(now.items.length - 1);
      else if (key === ' ' && !held(event)) {
        event.preventDefault();
        on?.toggle();
      } else if (key === 'r') player.current?.restart();
      else if (key === 'd') now.narrow ? setSheet(true) : setPanel(!now.panel);
      else if (key === 'e') void h.edit(now.focus);
      else if (!now.cut && !now.pair) return;
      else if (key === 'n') {
        event.preventDefault();
        setOpen('note');
      } else if (key === 'w') setOpen('reason');
      else if (now.cut) {
        if (key === 'k') void h.answer('keep');
        else if (key === 'm') void h.answer('maybe');
        else if (key === 'x') void h.answer('kill');
        else if (/^[1-5]$/.test(key)) h.change({ stars: now.draft.stars === Number(key) ? null : Number(key) });
        else if (key === '0') h.change({ stars: null });
        else if (key === 'h' && now.cut.video) {
          player.current?.pause();
          setWrong({ t: player.current?.now() ?? null });
        }
      } else if (now.pair) {
        if (key === 'a' || key === 'b') void h.choose(key);
        else if (key === 's') void h.choose('same');
      }
    };
    window.addEventListener('keydown', pressed);
    return () => window.removeEventListener('keydown', pressed);
  }, [setPanel]);

  if (!review)
    return (
      <Frame title="Review" serves="media shorts review">
        {problem ? <Failed title="The run could not be read">{problem}</Failed> : <Loading>Reading the run</Loading>}
      </Frame>
    );

  const over = at >= items.length;
  const progress = (
    <div className="flex min-w-0 items-center gap-3" data-slot="place-and-progress">
      <div className="flex shrink-0 items-center">
        <Tip text="The one before" keys="←" side="bottom">
          <Button variant="ghost" size="icon-sm" aria-label="The one before" disabled={at <= 0} onClick={() => go(at - 1)} data-slot="back">
            <ChevronLeft />
          </Button>
        </Tip>
        <span className="tabular min-w-16 text-center text-sm whitespace-nowrap sm:min-w-20" data-slot="place">
          {items.length ? (
            <>
              <span className="font-semibold">{Math.min(at + 1, items.length).toLocaleString()}</span>
              <span className="text-muted-foreground"> of {items.length.toLocaleString()}</span>
            </>
          ) : (
            <span className="text-muted-foreground">none</span>
          )}
        </span>
        <Tip text="The next one" keys="→" side="bottom">
          <Button variant="ghost" size="icon-sm" aria-label="The next one" disabled={over} onClick={() => go(at + 1)} data-slot="next">
            <ChevronRight />
          </Button>
        </Tip>
      </div>
      <Tip
        text={`${done} of these ${items.length} answered. In the whole run: ${review.judged} of ${count(review.cuts, 'cut')} judged${review.pairs_judged ? `, ${count(review.pairs_judged, 'pair')}` : ''}`}
        side="bottom"
      >
        <div className="min-w-0 max-sm:hidden" data-slot="judged">
          <ProgressLine value={done} max={items.length} label="Answered" said={`${review.judged.toLocaleString()} of ${review.cuts.toLocaleString()} judged`} />
        </div>
      </Tip>
    </div>
  );

  const actions = (
    <>
      <DropdownMenu>
        <Tip text="Which cuts are gone through" side="bottom">
          <DropdownMenuTrigger asChild>
            <Button variant="outline" size="sm" data-slot="mode-button" disabled={switching} aria-label={`Showing: ${MODES[review.mode].name}`}>
              {switching ? <Spinner /> : MODE_ICONS[review.mode]}
              <span className="max-md:hidden">{MODES[review.mode].name}</span>
              <ChevronDown className="opacity-60 max-sm:hidden" />
            </Button>
          </DropdownMenuTrigger>
        </Tip>
        <DropdownMenuContent align="end" className="w-80" data-slot="mode-menu">
          <DropdownMenuGroup>
            <DropdownMenuLabel>Go through</DropdownMenuLabel>
            <DropdownMenuRadioGroup value={review.mode} onValueChange={(value) => void show(value as Mode)}>
              {(Object.keys(MODES) as Mode[]).map((mode) => (
                <DropdownMenuRadioItem key={mode} value={mode} data-mode={mode} className="items-start" closeOnClick>
                  <div className="flex flex-col">
                    <span>{MODES[mode].name}</span>
                    <span className="text-xs text-muted-foreground">{MODES[mode].about}</span>
                  </div>
                </DropdownMenuRadioItem>
              ))}
            </DropdownMenuRadioGroup>
          </DropdownMenuGroup>
          {(review.mode === 'sample' || review.mode === 'pairs') && (
            <>
              <DropdownMenuSeparator />
              <DropdownMenuItem onClick={() => void show(review.mode, true)} data-slot="draw-again">
                <Shuffle />
                <div className="flex flex-col">
                  <span>Draw {review.mode === 'pairs' ? 'other pairs' : 'another sample'}</span>
                  <span className="text-xs text-muted-foreground">From what is not answered yet</span>
                </div>
              </DropdownMenuItem>
            </>
          )}
        </DropdownMenuContent>
      </DropdownMenu>
      <Tip text="What was said so far, in numbers" side="bottom">
        <Button variant="outline" size="sm" onClick={() => setNumbers(true)} data-slot="numbers-button" aria-label="The numbers">
          <ChartNoAxesColumn />
          <span className="max-md:hidden">Numbers</span>
        </Button>
      </Tip>
      <DropdownMenu>
        <Tip text="How the page behaves, and the reasons offered" side="bottom">
          <DropdownMenuTrigger asChild>
            <Button variant="ghost" size="icon-sm" aria-label="Options" data-slot="options-button">
              <Settings2 />
            </Button>
          </DropdownMenuTrigger>
        </Tip>
        <DropdownMenuContent align="end" className="w-72" data-slot="options-menu">
          <DropdownMenuCheckboxItem checked={advance} onCheckedChange={(checked) => setAdvance(checked)} data-option="advance">
            Go on to the next one after an answer
          </DropdownMenuCheckboxItem>
          <DropdownMenuCheckboxItem checked={autoplay} onCheckedChange={(checked) => setAutoplay(checked)} data-option="autoplay">
            Play each cut as it is shown
          </DropdownMenuCheckboxItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem onClick={() => setReasons(true)} data-slot="options-reasons">
            <Pencil />
            Edit the reasons offered…
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <div className="px-2 py-1.5 text-xs text-muted-foreground">
            Answers are added to <span className="font-mono">verdicts.jsonl</span> in the run’s folder, and written as notes by {review.by.replace(/^person:/, '')}.
          </div>
        </DropdownMenuContent>
      </DropdownMenu>
    </>
  );

  /** What can be done with a cut's script: opened in the cut editor, or found to make it again by hand. */
  const cutMenu = (which: Cut) => {
    const path = which.script ?? which.conv;
    const can = review.here && !!which.script;
    return (
      <div className="flex shrink-0 items-center">
        <Tip text={can ? 'Open its script in the cut editor: trim, drop and move its pieces, set its window' : review.here ? 'Its script is not in the run’s folder' : 'The cut editor opens on the machine the review runs on'} keys={can ? 'E' : undefined}>
          <Button variant="ghost" size="sm" disabled={!can} onClick={() => void edit(which)} data-slot="edit-cut" className="rounded-e-none">
            <Scissors />
            <span className="max-sm:hidden">Edit cut</span>
          </Button>
        </Tip>
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="ghost" size="icon-sm" aria-label="More for this cut" data-slot="cut-menu" className="w-6 rounded-s-none">
              <Ellipsis />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" side="top" className="w-72">
            <DropdownMenuItem disabled={!path} onClick={() => copy(path, 'The script’s path')} data-slot="copy-path">
              <ClipboardCopy />
              Copy the script’s path
            </DropdownMenuItem>
            <DropdownMenuItem disabled={!path} onClick={() => copy(`media shorts edit ${JSON.stringify(path)}`, 'The command that edits it')} data-slot="copy-edit">
              <SquareTerminal />
              Copy the command that edits it
            </DropdownMenuItem>
            <DropdownMenuItem disabled={!path} onClick={() => copy(`media shorts render ${JSON.stringify(path)} --preview`, 'The command that makes it again')} data-slot="copy-render">
              <SquareTerminal />
              Copy the command that makes it again
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <div className="px-2 py-1.5 text-xs break-all text-muted-foreground">{path || 'This cut has no script'}</div>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    );
  };
  const detailsToggle = (
    <Tip text={!narrow && panel ? 'Hide the details' : 'Where it came from, why it was picked, what it says'} keys="D">
      <Button
        variant={!narrow && panel ? 'secondary' : 'ghost'}
        size="icon-sm"
        aria-label="Details"
        aria-pressed={narrow ? sheet : panel}
        onClick={() => (narrow ? setSheet(true) : setPanel(!panel))}
        data-slot="details-button"
        className="sm:max-lg:hidden"
      >
        <PanelRight />
      </Button>
    </Tip>
  );

  const empty = !items.length ? (
    review.mode === 'pairs' ? (
      <Blank
        slot="empty-pairs"
        icon={<Columns2 />}
        title="No pairs to ask about"
        actions={
          <>
            <Button size="sm" onClick={() => void show('sample')}>
              Go through a sample
            </Button>
            <Button size="sm" variant="outline" onClick={() => setNumbers(true)}>
              The numbers
            </Button>
          </>
        }
      >
        A pair is two cuts of one recording, not asked before. {review.pairs_judged ? `${count(review.pairs_judged, 'pair')} answered already.` : 'This run has no two cuts of the same recording.'}
      </Blank>
    ) : review.mode === 'judged' ? (
      <Blank
        slot="empty-judged"
        icon={<History />}
        title="Nothing is judged yet"
        actions={
          <>
            <Button size="sm" onClick={() => void show('sample')}>
              Go through a sample
            </Button>
          </>
        }
      >
        What is answered is listed here, the last first, to look at again or answer again.
      </Blank>
    ) : review.cuts === 0 ? (
      <Blank slot="empty-run" icon={<Scissors />} title="This run has made no cuts yet">
        <code>media shorts run</code> writes them into this folder. Start the review again once it has made some.
      </Blank>
    ) : (
      <Blank
        slot="empty-all-judged"
        icon={<PartyPopper />}
        title="Every cut is judged"
        actions={
          <>
            <Button size="sm" onClick={() => setNumbers(true)}>
              The numbers
            </Button>
            <Button size="sm" variant="outline" onClick={() => void show('judged')}>
              Look at what was judged
            </Button>
            <Button size="sm" variant="outline" onClick={() => void show('pairs')}>
              Pairs
            </Button>
          </>
        }
      >
        All {count(review.cuts, 'cut')} of this run have an answer.
      </Blank>
    )
  ) : over ? (
    <Blank
      slot="done"
      icon={<PartyPopper />}
      title="That is all of them"
      actions={
        <>
          <Button size="sm" onClick={() => setNumbers(true)} data-slot="done-numbers">
            <ChartNoAxesColumn />
            The numbers
          </Button>
          {(review.mode === 'sample' || review.mode === 'pairs') && (
            <Button size="sm" variant="outline" onClick={() => void show(review.mode, true)} data-slot="done-again">
              <Shuffle />
              {review.mode === 'pairs' ? 'Other pairs' : 'Another sample'}
            </Button>
          )}
          <Button size="sm" variant="ghost" onClick={() => go(items.length - 1)} data-slot="done-back">
            <ChevronLeft />
            Go back
          </Button>
        </>
      }
    >
      {done} of these {items.length} answered
      {here.size ? `, ${here.size} of them now` : ''}. In the whole run, {review.judged.toLocaleString()} of {count(review.cuts, 'cut')} {review.judged === 1 ? 'is' : 'are'} judged.
    </Blank>
  ) : null;

  // Everything the page can do, for ⌘K: its keys, and what the header's menus hold.
  const commands: KeyGroup[] = [
    ...KEYS(!!pairs),
    {
      title: 'Which cuts',
      keys: [
        ...(Object.keys(MODES) as Mode[]).map((one) => ({ keys: [], does: `Go through: ${MODES[one].name.toLowerCase()}`, run: () => void show(one) })),
        ...(review.mode === 'sample' || review.mode === 'pairs' ? [{ keys: [], does: review.mode === 'pairs' ? 'Draw other pairs' : 'Draw another sample', run: () => void show(review.mode, true) }] : []),
        { keys: [], does: 'The numbers: what was said so far', run: () => setNumbers(true) },
      ],
    },
    {
      title: 'How the page behaves',
      keys: [
        { keys: [], does: advance ? 'Stay on a cut after answering it' : 'Go on to the next one after an answer', run: () => setAdvance(!advance) },
        { keys: [], does: autoplay ? 'Do not play each cut as it is shown' : 'Play each cut as it is shown', run: () => setAutoplay(!autoplay) },
        { keys: [], does: 'Edit the reasons offered…', run: () => setReasons(true) },
      ],
    },
  ];

  const next = items[at + 1];
  const ahead = next ? (isPair(next) ? next.a.video : next.video) : null;
  const shared = { speed, muted };

  return (
    <Frame
      title={review.run}
      hint={`${review.run}: ${count(review.cuts, 'cut')}, ${review.judged} judged`}
      progress={progress}
      actions={actions}
      onKeys={() => setKeys(true)}
      commands={commands}
      serves="media shorts review"
    >
      {empty ? (
        empty
      ) : (
        <div ref={work} className="flex min-h-0 flex-1 gap-3 max-lg:flex-col max-lg:overflow-y-auto" data-slot="work">
          {cut && (
            <Player
              key={cut.id}
              ref={player}
              cut={cut}
              autoplay={autoplay}
              aiming={aiming}
              onAimed={(how, point, t) => {
                setAiming(null);
                void correct({ what: how, t, point });
              }}
              onAimOver={() => setAiming(null)}
              stamp={<Stamp cut={cut} />}
              {...shared}
              onSpeed={setSpeed}
              onMuted={setMuted}
              more={
                <>
                  {cutMenu(cut)}
                  {detailsToggle}
                </>
              }
              className="flex-1 max-lg:h-[calc(100%-3rem)] max-lg:min-h-64 max-lg:flex-none max-sm:h-full"
            />
          )}
          {pair && (
            <div className="flex min-h-0 min-w-0 flex-1 flex-col gap-2 max-lg:h-[calc(100%-3rem)] max-lg:min-h-72 max-lg:flex-none max-sm:h-full" data-slot="pair">
              <div className="grid min-h-0 flex-1 grid-cols-2 gap-3">
                {(['a', 'b'] as const).map((which) => (
                  <div
                    key={`${pair[which].id}:${which}`}
                    data-side={which}
                    data-chosen={pair.said?.chose === which ? '' : undefined}
                    className={cn(
                      'flex min-h-0 min-w-0 flex-col gap-2 rounded-lg border p-2 transition-colors',
                      pair.said?.chose === which ? 'border-primary bg-primary/5' : side === which ? 'border-foreground/25' : 'border-transparent',
                    )}
                    onPointerDown={() => setSide(which)}
                  >
                    <div className="flex items-start gap-2">
                      <span className={cn('flex size-7 shrink-0 items-center justify-center rounded-md text-sm font-bold', pair.said?.chose === which ? 'bg-primary text-primary-foreground' : 'bg-muted')}>{which.toUpperCase()}</span>
                      <div className="min-w-0 flex-1">
                        <Headline cut={pair[which]} compact />
                      </div>
                    </div>
                    <Player
                      ref={which === 'a' ? player : second}
                      cut={pair[which]}
                      compact
                      autoplay={which === 'a' && autoplay}
                      {...shared}
                      onPlay={() => {
                        setSide(which);
                        (which === 'a' ? second : player).current?.pause();
                      }}
                      // A plays, then B.
                      onEnded={which === 'a' ? () => second.current?.restart() : undefined}
                      more={which === side ? cutMenu(pair[which]) : undefined}
                      className="flex-1"
                    />
                  </div>
                ))}
              </div>
              <div className="flex items-center justify-between gap-3 text-xs text-muted-foreground sm:max-lg:hidden">
                <span>A plays, then B. Click either to play it.</span>
                {detailsToggle}
              </div>
            </div>
          )}
          {focus && !narrow && (
            <aside
              key={`details:${focus.id}`}
              className={cn('shrink-0 overflow-y-auto rounded-lg border bg-card p-4 lg:w-[22rem] max-lg:overflow-visible', !panel && 'lg:hidden')}
              data-slot="details-panel"
            >
              <Details
                cut={focus}
                onGo={(t) => (pair ? (side === 'a' ? player : second) : player).current?.stand(t)}
                onTakeBack={(one) => void takeBack(focus.id, one)}
                onClose={() => setPanel(false)}
                head={
                  pair && (
                    <ToggleGroup variant="outline" size="sm" value={[side]} aria-label="Whose details" className="mb-3" onValueChange={(values: string[]) => values[0] && setSide(values[0] as 'a' | 'b')}>
                      <ToggleGroupItem value="a" aria-label="A">
                        A
                      </ToggleGroupItem>
                      <ToggleGroupItem value="b" aria-label="B">
                        B
                      </ToggleGroupItem>
                    </ToggleGroup>
                  )
                }
              />
            </aside>
          )}
          {/* On a phone the details come up over the cut as a sheet, when they are asked for. */}
          {focus && narrow && (
            <Sheet open={sheet} onOpenChange={setSheet}>
              <SheetContent side="bottom" className="max-h-[82dvh] gap-0 overflow-y-auto rounded-t-xl p-4 pt-5" data-slot="details-sheet">
                <SheetTitle className="sr-only">Details</SheetTitle>
                <SheetDescription className="sr-only">Where the cut came from, why it was picked, and what it says.</SheetDescription>
                <Details
                  cut={focus}
                  onGo={(t) => (pair ? (side === 'a' ? player : second) : player).current?.stand(t)}
                  onTakeBack={(one) => void takeBack(focus.id, one)}
                  
                  head={
                    pair && (
                      <ToggleGroup variant="outline" size="sm" value={[side]} aria-label="Whose details" className="mb-3" onValueChange={(values: string[]) => values[0] && setSide(values[0] as 'a' | 'b')}>
                        <ToggleGroupItem value="a" aria-label="A">
                          A
                        </ToggleGroupItem>
                        <ToggleGroupItem value="b" aria-label="B">
                          B
                        </ToggleGroupItem>
                      </ToggleGroup>
                    )
                  }
                />
              </SheetContent>
            </Sheet>
          )}
        </div>
      )}

      {!empty && item && (
        <div className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-2 rounded-lg border bg-card px-3 py-2" data-slot="answer-bar">
          {cut ? (
            <Verdicts said={cut.said?.verdict ?? null} busy={busy} onAnswer={(verdict) => void answer(verdict)} />
          ) : (
            <Choices said={pair?.said?.chose ?? null} busy={busy} onAnswer={(chose) => void choose(chose)} />
          )}
          <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3 gap-y-2 max-sm:gap-x-1">
            <With draft={draft} chips={review.chips} stars={!!cut} open={open} onOpen={setOpen} onDraft={change} onEditReasons={() => setReasons(true)} />
            <span className={cn('text-xs transition-opacity', busy ? 'text-muted-foreground opacity-100' : 'opacity-0 max-sm:hidden')} role="status">
              Keeping…
            </span>
            <span className="grow max-sm:hidden" />
            {cut && (
              <Wrong
                cut={cut}
                open={!!wrong}
                at={wrong?.t ?? null}
                disabled={!cut.video}
                onOpenChange={(next) => {
                  if (next) player.current?.pause();
                  setWrong(next ? { t: player.current?.now() ?? null } : null);
                }}
                onFix={(what, should) => void correct({ what, t: wrong?.t ?? player.current?.now() ?? null, should })}
                onAim={(how) => setAiming(how)}
              />
            )}
          </div>
        </div>
      )}

      {items.length > 0 && <Queue items={items} at={over ? -1 : at} onShow={go} />}
      {ahead && <video key={ahead} src={ahead} preload="auto" muted className="hidden" aria-hidden />}

      <Keys open={keys} onOpenChange={setKeys} groups={KEYS(!!pairs)} />
      <Numbers open={numbers} onOpenChange={setNumbers} run={review.run} />
      <Reasons
        open={reasons}
        onOpenChange={setReasons}
        chips={review.chips}
        own={review.chips_own}
        usual={review.usual}
        onSaved={(told, what) => {
          setReview((was) => was && { ...was, chips: told.chips, chips_own: told.chips_own });
          toast.success({ message: what, description: told.chips_own ? 'Written as chips.txt in the run’s folder.' : 'The run’s chips.txt is gone.' });
        }}
      />
    </Frame>
  );
}

