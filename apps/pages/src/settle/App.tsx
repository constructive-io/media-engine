import { Alert, AlertDescription, AlertTitle } from '@constructive-io/ui/alert';
import { Badge } from '@constructive-io/ui/badge';
import { Button } from '@constructive-io/ui/button';
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogPanel, DialogPopup, DialogTitle } from '@constructive-io/ui/dialog';
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@constructive-io/ui/empty';
import { Input } from '@constructive-io/ui/input';
import { Kbd } from '@constructive-io/ui/kbd';
import { Popover, PopoverContent, PopoverTrigger } from '@constructive-io/ui/popover';
import { Progress } from '@constructive-io/ui/progress';
import { Spinner } from '@constructive-io/ui/spinner';
import { Switch } from '@constructive-io/ui/switch';
import { toast as say } from '@constructive-io/ui/toast';
import { Check, ChevronLeft, ChevronRight, CircleHelp, ListChecks, PartyPopper, SearchCheck, TriangleAlert, Undo2, UserRound } from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { Keys } from '../shared/Keys';
import { Refused, get, post, said } from '../shared/api';
import { cn } from '../shared/cn';
import { Crop, type CropHandle } from './Crop';
import { Frame } from './Frame';
import { Places } from './Places';
import { Readings } from './Readings';
import { Tip } from './Tip';
import { type Choice, type Item, type Listing, count, kindOf } from './types';

const KEYS = [
  {
    title: 'Going through them',
    keys: [
      { keys: ['←', '→'], does: 'The one before, the one after' },
      { keys: ['N'], does: 'The next one still to settle' },
      { keys: ['Home', 'End'], does: 'The first one, the end' },
      { keys: ['?'], does: 'These keys' },
    ],
  },
  {
    title: 'Settling',
    keys: [
      { keys: ['1'], does: 'As the main reader read it' },
      { keys: ['2'], does: 'As the second reader read it' },
      { keys: ['E'], does: 'Type what the page says' },
      { keys: ['Enter'], does: 'Keep what is typed' },
      { keys: ['U'], does: 'Take a choice back' },
      { keys: ['⌘ / Ctrl', 'Z'], does: 'Undo the last thing done' },
    ],
  },
  {
    title: 'Looking at the page',
    keys: [
      { keys: ['+', '−'], does: 'Closer, further away' },
      { keys: ['0'], does: 'Back to the line' },
      { keys: ['⌘ / Ctrl', 'scroll'], does: 'Closer where the pointer is (or pinch)' },
      { keys: ['Drag'], does: 'Move about the crop' },
      { keys: ['Double-click'], does: 'Close to a place, or back' },
    ],
  },
];

function kept<T>(name: string, otherwise: T): T {
  try {
    const found = localStorage.getItem(`media-settle:${name}`);
    return found == null ? otherwise : (JSON.parse(found) as T);
  } catch {
    return otherwise;
  }
}
function keep(name: string, value: unknown): void {
  try {
    localStorage.setItem(`media-settle:${name}`, JSON.stringify(value));
  } catch {
    /* nowhere to keep it: it is as it was next time */
  }
}

const refused = (error: unknown) => say.error({ message: error instanceof Refused ? 'That was not done' : 'The engine did not answer', description: said(error) });

/** What stood at a place before something was done there, to put back. */
type Undo = { n: number; chosen: string | null; by: string };

/** The next place still to settle after `from`, going round to those before it; the end when there is none. */
function nextOpen(items: Item[], from: number): number {
  for (let k = 1; k <= items.length; k += 1) {
    const n = (from + k) % (items.length + 1);
    if (n < items.length && items[n].chosen == null) return n;
  }
  return items.length;
}

const sentence = (words: string): string => (words ? `${words[0].toUpperCase()}${words.slice(1)}.` : '');
const quoted = (words: string | null): string => (words ? `“${words}”` : 'nothing');

export function App() {
  const [listing, setListing] = useState<Listing | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [at, setAt] = useState(0);
  const [by, setBy] = useState<string>(() => kept('by', ''));
  const [advance, setAdvance] = useState<boolean>(() => kept('advance', true));
  const [typing, setTyping] = useState(false);
  const [asking, setAsking] = useState<{ n: number; chosen: string } | null>(null);
  const [name, setName] = useState('');
  const [keys, setKeys] = useState(false);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState('');
  const [undos, setUndos] = useState<Undo[]>([]);
  const crop = useRef<CropHandle>(null);
  const moving = useRef(0);
  const flash = useRef(0);
  const placed = useRef(false);
  const reading = useRef('');

  const items = useMemo(() => listing?.items ?? [], [listing]);
  const made = listing?.made ?? '';
  const done = useMemo(() => items.filter((item) => item.chosen != null).length, [items]);
  const left = items.length - done;
  const item = at < items.length ? items[at] : null;

  const load = useCallback(async () => {
    try {
      const told = await get<Listing>('/api/items');
      // Read again since: what was done on the old list cannot be undone on this one.
      if (reading.current && reading.current !== told.made) setUndos([]);
      reading.current = told.made;
      setListing(told);
      setBy((mine) => mine || told.by);
      setProblem(null);
      if (!placed.current) {
        // It starts on the first one still to settle; on the end when there is none.
        placed.current = true;
        const first = told.items.findIndex((one) => one.chosen == null);
        setAt(first < 0 ? told.items.length : first);
      } else setAt((was) => Math.min(was, told.items.length));
    } catch (error) {
      setProblem(said(error));
    }
  }, []);
  useEffect(() => void load(), [load]);

  useEffect(() => {
    if (listing) document.title = `Settle ${listing.name}`;
  }, [listing]);

  // The crops either side of the one shown are fetched before they are asked for, so an arrow shows one at once.
  useEffect(() => {
    for (const near of [items[at + 1], items[at - 1]]) if (near?.crop) new Image().src = `/api/crop?n=${near.n}&v=${made}`;
  }, [items, at, made]);

  const show = useCallback(
    (to: number) => {
      window.clearTimeout(moving.current);
      setTyping(false);
      setAt(Math.max(0, Math.min(items.length, to)));
    },
    [items.length],
  );

  const took = useCallback((told: Item, word: string) => {
    setListing((was) => (was ? { ...was, items: was.items.map((one) => (one.n === told.n ? told : one)) } : was));
    setSaved(word);
    window.clearTimeout(flash.current);
    flash.current = window.setTimeout(() => setSaved(''), 1600);
  }, []);

  /** What the engine would not do is said, and the page shows what the engine has. */
  const failed = useCallback(
    (error: unknown) => {
      refused(error);
      void load();
    },
    [load],
  );

  /** Settle a place as `chosen`. The first time, it goes on to the next one still to settle. */
  const settle = useCallback(
    async (n: number, chosen: string, who: string = by, record = true) => {
      const was = items[n];
      if (!was) return;
      if (!who.trim()) {
        setName('');
        return setAsking({ n, chosen });
      }
      if (record && was.chosen === chosen && was.by === who.trim()) return setTyping(false);
      window.clearTimeout(moving.current);
      setBusy(true);
      try {
        const told = await post<Choice>('/api/choose', { made, n, chosen, by: who.trim() });
        took(told.item, record ? 'Saved' : 'Put back');
        setTyping(false);
        if (record) setUndos((old) => [...old.slice(-49), { n, chosen: was.chosen, by: was.by }]);
        if (!told.placed) say.warning({ message: 'Kept, but not put into the text', description: `Its place was not found once and once only in ${listing?.name ?? 'the text'}: put it in by hand.` });
        if (record && advance && was.chosen == null) {
          const next = nextOpen(items.map((one) => (one.n === n ? told.item : one)), n);
          moving.current = window.setTimeout(() => setAt((now) => (now === n ? next : now)), 380);
        }
      } catch (error) {
        failed(error);
      } finally {
        setBusy(false);
      }
    },
    [by, items, made, advance, listing?.name, took, failed],
  );

  /** Take a choice back: the main reader's words stand again, and the place is to settle again. */
  const takeBack = useCallback(
    async (n: number, record = true) => {
      const was = items[n];
      if (!was || was.chosen == null) return;
      window.clearTimeout(moving.current);
      setBusy(true);
      try {
        const told = await post<Choice>('/api/take-back', { made, n });
        took(told.item, 'Taken back');
        setTyping(false);
        if (record) setUndos((old) => [...old.slice(-49), { n, chosen: was.chosen, by: was.by }]);
        if (!told.placed) say.warning({ message: 'Taken back, but the text is as it was', description: `Its place was not found once and once only in ${listing?.name ?? 'the text'}: put the main reader's words back by hand.` });
      } catch (error) {
        failed(error);
      } finally {
        setBusy(false);
      }
    },
    [items, made, listing?.name, took, failed],
  );

  const undo = useCallback(() => {
    const last = undos[undos.length - 1];
    if (!last || busy) return;
    setUndos((old) => old.slice(0, -1));
    show(last.n);
    if (last.chosen == null) void takeBack(last.n, false);
    else void settle(last.n, last.chosen, last.by || by, false);
  }, [undos, busy, show, takeBack, settle, by]);

  // The keys. What is typed into a field is the field's; while a card or a menu is open, the keys are its.
  const handlers = useRef({ show, settle, takeBack, undo });
  handlers.current = { show, settle, takeBack, undo };
  const now = useRef({ at, items, item, busy });
  now.current = { at, items, item, busy };
  useEffect(() => {
    const pressed = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement;
      if (/INPUT|TEXTAREA|SELECT/.test(target.tagName) || target.isContentEditable) return;
      if (document.querySelector('[role="dialog"], [role="alertdialog"], [role="menu"]')) return;
      const h = handlers.current;
      const on = now.current;
      const key = event.key.length === 1 ? event.key.toLowerCase() : event.key;
      if ((event.metaKey || event.ctrlKey) && key === 'z' && !event.shiftKey) {
        event.preventDefault();
        return h.undo();
      }
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (key === '?') setKeys(true);
      else if (key === 'Escape') setTyping(false);
      else if (key === 'ArrowRight') h.show(on.at + 1);
      else if (key === 'ArrowLeft') h.show(on.at - 1);
      else if (key === 'Home') h.show(0);
      else if (key === 'End') h.show(on.items.length);
      else if (key === 'n') h.show(nextOpen(on.items, on.at));
      else if (key === 'Enter' && !on.item && target.tagName !== 'BUTTON') h.show(nextOpen(on.items, on.at));
      else if (on.item && !on.busy && key === '1') void h.settle(on.item.n, on.item.main);
      else if (on.item && !on.busy && key === '2') void h.settle(on.item.n, on.item.second);
      else if (on.item && key === 'e') setTyping(true);
      else if (on.item && !on.busy && (key === 'u' || key === 'Backspace' || key === 'Delete')) void h.takeBack(on.item.n);
      else if (on.item && (key === '+' || key === '=')) crop.current?.zoom(1.4);
      else if (on.item && (key === '-' || key === '_')) crop.current?.zoom(1 / 1.4);
      else if (on.item && key === '0') crop.current?.reset();
      else return;
      event.preventDefault();
    };
    window.addEventListener('keydown', pressed);
    return () => window.removeEventListener('keydown', pressed);
  }, []);

  // A button clicked with the pointer does not keep the keys: an arrow moves on, and does not press it again.
  useEffect(() => {
    const clicked = (event: MouseEvent) => {
      if (event.detail === 0) return; // pressed with a key: the focus is where it was put
      const button = (event.target as HTMLElement).closest?.('button');
      if (button && button.closest('[data-slot="readings"], [data-slot="places"], [data-slot="place-bar"], [data-slot="crop"], [data-slot="standing"], [data-slot="progress"]')) button.blur();
    };
    document.addEventListener('click', clicked);
    return () => document.removeEventListener('click', clicked);
  }, []);

  if (!listing)
    return (
      <Frame title="Settle">
        {problem ? (
          <Alert variant="destructive">
            <AlertDescription>{problem}</AlertDescription>
          </Alert>
        ) : (
          <div className="flex items-center gap-2 text-sm text-muted-foreground">
            <Spinner decorative /> Reading what there is to settle
          </div>
        )}
      </Frame>
    );

  const unplaced = items.filter((one) => one.chosen != null && one.placed === false);
  const kinds = { main: 0, second: 0, own: 0 };
  for (const one of items) {
    const kind = kindOf(one);
    if (kind) kinds[kind] += 1;
  }

  const progress = items.length > 0 && (
    <div className="flex min-w-0 items-center gap-2.5 text-sm" data-slot="progress">
      <Progress value={done} max={items.length} className="w-28 max-sm:w-20" aria-label="How many are settled" />
      <span className="tabular whitespace-nowrap text-muted-foreground" data-slot="progress-said">
        {done.toLocaleString()} of {items.length.toLocaleString()} settled
      </span>
      {left === 0 ? (
        <Badge variant="success" data-slot="all-settled">
          All settled
        </Badge>
      ) : (
        <Tip text="Go to the next one still to settle" keys="N" side="bottom">
          <Button variant="link" size="sm" className="h-auto px-0" data-slot="to-go" onClick={() => show(nextOpen(items, at))}>
            {left.toLocaleString()} to go
          </Button>
        </Tip>
      )}
    </div>
  );

  const actions = (
    <>
      <span className={cn('text-xs text-success transition-opacity max-sm:hidden', saved ? 'opacity-100' : 'opacity-0')} role="status" data-slot="saved">
        {saved}
      </span>
      <Tip text="Undo the last thing done" keys="⌘Z" side="bottom">
        <Button variant="ghost" size="icon-sm" aria-label="Undo" data-slot="undo" disabled={!undos.length || busy} onClick={undo}>
          <Undo2 />
        </Button>
      </Tip>
      <Popover>
        <Tip text="Whose name is kept with each choice, and what happens after one" side="bottom">
          <PopoverTrigger asChild>
            <Button variant="outline" size="sm" data-slot="who" className="max-w-48">
              <UserRound />
              <span className="truncate">{by.trim() || 'Your name'}</span>
            </Button>
          </PopoverTrigger>
        </Tip>
        <PopoverContent align="end" className="flex w-72 flex-col gap-3">
          <label className="flex flex-col gap-1.5 text-sm font-medium">
            Your name
            <Input
              size="sm"
              value={by}
              autoComplete="off"
              spellCheck={false}
              placeholder="Who is settling"
              data-slot="who-input"
              onChange={(event) => {
                setBy(event.target.value);
                keep('by', event.target.value.trim());
              }}
            />
            <span className="text-xs font-normal text-muted-foreground">Kept with each choice you make, and said in the report.</span>
          </label>
          <label className="flex items-center justify-between gap-3 border-t pt-3 text-sm">
            Go to the next one after settling
            <Switch
              checked={advance}
              data-slot="advance"
              onCheckedChange={(checked) => {
                setAdvance(checked);
                keep('advance', checked);
              }}
            />
          </label>
        </PopoverContent>
      </Popover>
      <Tip text="Keys" keys="?" side="bottom">
        <Button variant="ghost" size="icon-sm" aria-label="Keys" onClick={() => setKeys(true)}>
          <CircleHelp />
        </Button>
      </Tip>
    </>
  );

  const hint = `${listing.name}${listing.source ? `, read from ${listing.source}` : ''}${listing.readers.length ? `\nReaders: ${listing.readers.join(', ')}` : ''}`;

  if (!items.length)
    return (
      <Frame title={`Settle ${listing.name}`} hint={hint}>
        <div className="flex min-h-0 flex-1 items-center justify-center overflow-y-auto rounded-lg border border-dashed">
          <Empty data-slot="empty-nothing">
            <EmptyHeader>
              <EmptyMedia variant="icon">
                <SearchCheck />
              </EmptyMedia>
              <EmptyTitle>Nothing to settle</EmptyTitle>
              <EmptyDescription>
                {listing.read > 0 && listing.readers.length < 2 ? (
                  <>
                    Each page of <span className="font-medium text-foreground">{listing.name}</span> was read by one reader only, so nothing was compared. Read it again with a second reader (<code>--reader</code>) to have every word checked.
                  </>
                ) : (
                  <>
                    The readers left no disagreement in <span className="font-medium text-foreground">{listing.name}</span> for a person to settle: where they differed, the witnesses read what the main reader read.
                  </>
                )}
              </EmptyDescription>
            </EmptyHeader>
            <EmptyContent>
              <p className="text-xs text-muted-foreground">You can close this page, and stop the engine with Ctrl-C where it was started.</p>
            </EmptyContent>
          </Empty>
        </div>
      </Frame>
    );

  const kind = item ? kindOf(item) : null;
  /** The name asked for is given: it is kept, and what was picked is settled with it. */
  const named = () => {
    const who = name.trim();
    if (!who || !asking) return;
    setBy(who);
    keep('by', who);
    setAsking(null);
    void settle(asking.n, asking.chosen, who);
  };
  return (
    <Frame title={`Settle ${listing.name}`} hint={hint} progress={progress} actions={actions}>
      <div className="flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto" data-slot="place">
        {item ? (
          <>
            <Crop
              key={`${made}:${item.n}`}
              ref={crop}
              src={item.crop ? `/api/crop?n=${item.n}&v=${made}` : null}
              label={listing.label}
              box={item.box}
              page={item.page}
              none={
                item.earlier
                  ? 'It was settled before the document was last read, so no crop was drawn of it. Take the choice back and read the document again to see the page here.'
                  : `No reader said where its lines are, so the place could not be found. Look at page ${item.page}${listing.source ? ` of ${listing.source}` : ''}.`
              }
            />
            <div className="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-1" data-slot="place-bar">
              <div className="flex min-w-0 flex-1 flex-wrap items-baseline gap-x-3 gap-y-0.5">
                <span className="tabular text-sm font-semibold whitespace-nowrap" data-slot="place-said">
                  {(at + 1).toLocaleString()} of {items.length.toLocaleString()}
                  <span className="font-normal text-muted-foreground"> · page {item.page}</span>
                </span>
                <span className="min-w-0 text-sm text-muted-foreground" data-slot="why">
                  {sentence(item.why)}
                  {item.earlier ? ' Settled before the document was last read.' : ''}
                </span>
              </div>
              <div className="flex items-center gap-0.5">
                <Tip text="The one before" keys="←">
                  <Button variant="ghost" size="icon-sm" aria-label="The one before" data-slot="before" disabled={at === 0} onClick={() => show(at - 1)}>
                    <ChevronLeft />
                  </Button>
                </Tip>
                <Tip text={at === items.length - 1 ? 'The end' : 'The one after'} keys="→">
                  <Button variant="ghost" size="icon-sm" aria-label="The one after" data-slot="after" onClick={() => show(at + 1)}>
                    <ChevronRight />
                  </Button>
                </Tip>
              </div>
            </div>
            <Readings item={item} readers={listing.readers} typing={typing} disabled={busy} onPick={(chosen) => void settle(item.n, chosen)} onTyping={setTyping} />
            <div className="flex min-h-8 shrink-0 flex-wrap items-center gap-x-3 gap-y-1 text-sm" data-slot="standing" data-settled={item.chosen != null ? '' : undefined}>
              {item.chosen != null ? (
                <>
                  <span className="flex min-w-0 items-center gap-1.5" title={item.at ? new Date(item.at).toLocaleString() : undefined}>
                    <Check className="size-4 shrink-0 text-success" strokeWidth={3} />
                    <span className="min-w-0 truncate">
                      Settled as <span className="font-semibold">{quoted(item.chosen)}</span>
                      <span className="text-muted-foreground">
                        {kind === 'main' ? ', as the main reader read it' : kind === 'second' ? ', as the second reader read it' : ''}
                        {item.by ? `, by ${item.by}` : ''}
                      </span>
                    </span>
                  </span>
                  {item.placed === false && (
                    <span className="flex items-center gap-1.5 text-warning" data-slot="not-placed">
                      <TriangleAlert className="size-4 shrink-0" />
                      Kept, but its place was not found in the text: put it in by hand
                    </span>
                  )}
                  <span className="grow" />
                  <Button variant="ghost" size="xs" data-slot="take-back" disabled={busy} onClick={() => void takeBack(item.n)}>
                    <Undo2 />
                    Take back
                    <Kbd>U</Kbd>
                  </Button>
                </>
              ) : (
                <span className="text-muted-foreground">Go by the page, not by what reads better: a model’s fix reads well.</span>
              )}
            </div>
          </>
        ) : (
          <div className="flex min-h-0 flex-1 items-center justify-center overflow-y-auto rounded-lg border border-dashed">
            {left === 0 ? (
              <Empty data-slot="end-all-settled">
                <EmptyHeader>
                  <EmptyMedia variant="icon">
                    <PartyPopper />
                  </EmptyMedia>
                  <EmptyTitle>All {items.length.toLocaleString()} settled</EmptyTitle>
                  <EmptyDescription>
                    {[kinds.main && `${kinds.main.toLocaleString()} as the main reader read`, kinds.second && `${kinds.second.toLocaleString()} as the second read`, kinds.own && `${kinds.own.toLocaleString()} typed by hand`]
                      .filter(Boolean)
                      .join(', ')}
                    . Each is in <span className="font-medium text-foreground">{listing.name}</span> now, kept with who settled it, and put in again each time the document is read.
                  </EmptyDescription>
                </EmptyHeader>
                <EmptyContent>
                  {unplaced.length > 0 && (
                    <Alert variant="warning" className="text-left" data-slot="end-unplaced">
                      <TriangleAlert />
                      <AlertTitle>{count(unplaced.length, 'choice')} could not be put into the text</AlertTitle>
                      <AlertDescription>
                        The words around {unplaced.length === 1 ? 'it' : 'them'} were not found once and once only. Put {unplaced.length === 1 ? 'it' : 'them'} in by hand:{' '}
                        {unplaced.slice(0, 6).map((one, k) => (
                          <span key={one.n}>
                            {k > 0 && ', '}
                            <button type="button" className="font-medium underline underline-offset-2 outline-none focus-visible:ring-2 focus-visible:ring-ring" onClick={() => show(one.n)}>
                              {quoted(one.chosen)} on page {one.page}
                            </button>
                          </span>
                        ))}
                        {unplaced.length > 6 ? ` and ${unplaced.length - 6} more` : ''}.
                      </AlertDescription>
                    </Alert>
                  )}
                  <div className="flex flex-wrap justify-center gap-2">
                    <Button size="sm" variant="outline" data-slot="end-again" onClick={() => show(0)}>
                      <ListChecks />
                      Look through them again
                    </Button>
                  </div>
                  <p className="text-xs text-muted-foreground">You can close this page, and stop the engine with Ctrl-C where it was started.</p>
                </EmptyContent>
              </Empty>
            ) : (
              <Empty data-slot="end-some-left">
                <EmptyHeader>
                  <EmptyMedia variant="icon">
                    <ListChecks />
                  </EmptyMedia>
                  <EmptyTitle>{left.toLocaleString()} still to settle</EmptyTitle>
                  <EmptyDescription>
                    {done.toLocaleString()} of {items.length.toLocaleString()} are settled and in <span className="font-medium text-foreground">{listing.name}</span>. What is left stands as the main reader read it until it is settled.
                  </EmptyDescription>
                </EmptyHeader>
                <EmptyContent>
                  <Button size="sm" data-slot="end-next" onClick={() => show(nextOpen(items, at))}>
                    Go to the next one
                    <Kbd>N</Kbd>
                  </Button>
                </EmptyContent>
              </Empty>
            )}
          </div>
        )}
      </div>

      <Places items={items} at={at} onShow={show} />

      <Keys open={keys} onOpenChange={setKeys} groups={KEYS} />
      <Dialog open={asking != null} onOpenChange={(open) => !open && setAsking(null)}>
        <DialogPopup className="sm:max-w-md" data-slot="who-asked">
          <DialogHeader>
            <DialogTitle>Who is settling?</DialogTitle>
            <DialogDescription>Your name is kept with each choice you make, and said in the report. It is asked once.</DialogDescription>
          </DialogHeader>
          <DialogPanel>
            <Input
              autoFocus
              value={name}
              autoComplete="off"
              spellCheck={false}
              placeholder="Your name"
              aria-label="Your name"
              data-slot="who-asked-input"
              onChange={(event) => setName(event.target.value)}
              onKeyDown={(event) => {
                if (event.key !== 'Enter') return;
                event.preventDefault();
                named();
              }}
            />
          </DialogPanel>
          <DialogFooter>
            <Button variant="outline" onClick={() => setAsking(null)}>
              Cancel
            </Button>
            <Button disabled={!name.trim()} data-slot="who-asked-go" onClick={named}>
              Settle it
            </Button>
          </DialogFooter>
        </DialogPopup>
      </Dialog>
    </Frame>
  );
}
