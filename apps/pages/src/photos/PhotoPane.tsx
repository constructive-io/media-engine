import { Badge } from '@constructive-io/ui/badge';
import { Button } from '@constructive-io/ui/button';
import { DropdownMenu, DropdownMenuCheckboxItem, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from '@constructive-io/ui/dropdown-menu';
import { Input } from '@constructive-io/ui/input';
import { Kbd } from '@constructive-io/ui/kbd';
import { Popover, PopoverContent, PopoverTrigger } from '@constructive-io/ui/popover';
import { CalendarDays, Check, CheckCheck, ClipboardCopy, Ellipsis, FolderInput, FolderOpen, PanelRight, ScanFace, Undo2, UserRoundPlus, X } from 'lucide-react';
import { type ReactNode, useCallback, useEffect, useRef, useState } from 'react';

import { get, post } from '../shared/api';
import { cn } from '../shared/cn';
import { Tip } from '../shared/Tip';
import { held } from '../shared/pressed';
import { useStamp } from '../shared/Stamp';
import { resultToast, say } from '../shared/toasts';
import { count } from '../shared/words';
import { type Box, Viewer } from './Viewer';
import { FaceThumb } from './bits';
import { FaceMenu, faceSaid, useFaceActions } from './faces';
import { asking } from './Cards';
import { refused, useKeys, usePage } from './state';
import { type Face, type Photo, SOURCES, type Sorted, guessed } from './types';

/** When photographs were taken, said by a person as finely as it is known; or what a person said, taken back. */
export function DateEditor({ ids, date, source, onDone }: { ids: string[]; date?: string | null; source?: string | null; onDone(): void }) {
  const page = usePage();
  const [text, setText] = useState('');
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const many = ids.length > 1;
  const set = async (when: string | null) => {
    setBusy(true);
    setProblem(null);
    try {
      const told = await post<{ changed: number; date: string | null; renamed?: number }>('/api/date', { photos: ids, when });
      say.success({
        message: when ? `${many ? count(told.changed, 'photograph') : 'Photograph'} dated ${told.date}` : many ? `${count(told.changed, 'date')} a person gave taken back` : 'Back to the date the file gives',
        description: told.renamed ? `${count(told.renamed, 'sorted photograph')} renamed to say so.` : undefined,
      });
      onDone();
      await page.refresh();
    } catch (error) {
      setProblem(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="flex flex-col gap-2.5" data-slot="date-editor">
      <div>
        <div className="text-sm font-semibold">{many ? `When ${ids.length.toLocaleString()} photographs were taken` : 'When it was taken'}</div>
        {!many && (
          <div className="text-xs text-muted-foreground">
            {date ? (
              <>
                Now <span className="text-foreground">{date}</span>, {SOURCES[source ?? ''] ?? 'of unknown source'}.
              </>
            ) : (
              'Nothing says when it was taken.'
            )}
          </div>
        )}
      </div>
      <form
        className="flex gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          if (text.trim()) void set(text.trim());
        }}
      >
        <Input size="sm" autoFocus autoComplete="off" spellCheck={false} aria-label="When it was taken" placeholder="1987-12-25" value={text} onChange={(event) => setText(event.target.value)} className="min-w-0 flex-1" />
        <Button size="sm" type="submit" disabled={!text.trim() || busy} data-slot="date-set">
          Set
        </Button>
      </form>
      <p className={cn('text-xs', problem ? 'text-destructive' : 'text-muted-foreground')} aria-live="polite">
        {problem ?? 'As finely as you know it: 1987-12-25, 1987-12, Dec 1987, 1987 or 1980s.'}
      </p>
      {(many || source === 'person') && (
        <Button size="xs" variant="ghost" className="self-start" disabled={busy} data-slot="date-clear" onClick={() => void set(null)}>
          <Undo2 />
          {many ? 'Take back the dates a person gave' : 'Take back this date, and read the file’s again'}
        </Button>
      )}
    </div>
  );
}

function Section({ title, action, children }: { title: string; action?: ReactNode; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-2">
      <div className="flex min-h-6 items-center justify-between gap-2">
        <h3 className="text-xs font-medium text-muted-foreground">{title}</h3>
        {action}
      </div>
      {children}
    </section>
  );
}

function FaceRow({ face, lit, onLit }: { face: Face; lit: boolean; onLit(id: string | null): void }) {
  const act = useFaceActions();
  return (
    <li className={cn('flex items-center gap-2 rounded-md py-1 pe-1 ps-1', lit && 'bg-muted')} onMouseEnter={() => onLit(face.id)} onMouseLeave={() => onLit(null)} data-face-row={face.id}>
      <FaceMenu face={face} side="left">
        <button type="button" className="flex min-w-0 flex-1 items-center gap-2.5 rounded-md text-left outline-none focus-visible:ring-2 focus-visible:ring-ring" aria-label={`${faceSaid(face)}. Click to say who it is`}>
          <FaceThumb id={face.id} className={cn('size-9', face.ignored && 'opacity-50')} />
          <span className="min-w-0 flex-1">
            <span className={cn('block truncate text-sm', face.name ? 'font-medium' : 'text-muted-foreground', face.suggestedName && !face.name && 'text-foreground')}>{faceSaid(face)}</span>
            {!face.name && face.suggestedName && face.likeness != null && <span className="block text-xs text-muted-foreground">suggested, {Math.round(face.likeness * 100)}% alike</span>}
          </span>
        </button>
      </FaceMenu>
      {!face.name && !face.ignored && face.suggested && (
        <>
          <Tip text={`Yes, ${face.suggestedName}`}>
            <Button size="icon-xs" variant="outline" aria-label={`Yes, ${face.suggestedName}`} onClick={() => void act.name([face.id], face.suggested!, false, face.suggestedName ?? '')}>
              <Check />
            </Button>
          </Tip>
          <Tip text={`Not ${face.suggestedName}`}>
            <Button size="icon-xs" variant="ghost" aria-label={`Not ${face.suggestedName}`} onClick={() => void act.refuse([face.id])}>
              <X />
            </Button>
          </Tip>
        </>
      )}
    </li>
  );
}

/**
 * One photograph and everything that is said of it: the picture with its faces, and under it its name, its date,
 * who is in it and whether it is done. What is known of the file is beside it when asked for. The arrow keys go to
 * the photograph before and after; what is said is kept as it is said.
 */
export function PhotoPane({
  id,
  position,
  keys = true,
  onStep,
  onDone,
  onEscape,
}: {
  id: string;
  /** Where it is in what is gone through, in words: `3 of 120`. */
  position: string;
  /** Whether the keys are this photograph's now. */
  keys?: boolean;
  onStep(by: number): void;
  /** It was marked done: `gone` when it was sorted too, so it may no longer be in the list it was in. */
  onDone(gone: boolean): void;
  /** Esc, when there is nothing of the photograph's own to let go of. */
  onEscape?(): void;
}) {
  const page = usePage();
  const { prefs, setPrefs, summary } = page;
  const [photo, setPhoto] = useState<Photo | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [drawing, setDrawing] = useState(false);
  const [lit, setLit] = useState<string | null>(null);
  const [dating, setDating] = useState(false);
  const act = useFaceActions();
  const shown = useRef(id);
  shown.current = id;

  useEffect(() => {
    setPhoto((was) => (was?.id === id ? was : null));
    setProblem(null);
    let stale = false;
    get<Photo>(`/api/photo/${id}`)
      .then((told) => !stale && setPhoto(told))
      .catch((error) => !stale && setProblem(error instanceof Error ? error.message : String(error)));
    return () => {
      stale = true;
    };
  }, [id, page.version]);
  useEffect(() => {
    setDrawing(false);
    setLit(null);
    setDating(false);
  }, [id]);

  const here = photo?.id === id ? photo : null;
  const faces = (here?.faces ?? []).filter((face) => !face.ignored);
  const aside = (here?.faces ?? []).filter((face) => face.ignored);
  const offered = faces.find((face) => !face.name && face.suggested);
  const auto = prefs.auto && !!prefs.into.trim();
  const [mark, stamp] = useStamp();

  const done = useCallback(async () => {
    if (!here || here.sorted || !here.willBe) return;
    if (here.done && !auto) return onDone(false);
    // Sorting at once moves a file: the first time while the page is open, it is shown on a card and asked.
    if (auto && asking.done) return page.act({ kind: 'sort', photos: [here.id], first: true, then: () => shown.current === here.id && onDone(true) });
    stamp('good', auto ? 'Done, and sorted' : 'Done', <Check strokeWidth={3} />);
    try {
      const told = await post<Partial<Sorted> & { done: number }>('/api/done', { photos: [here.id], ...(auto ? { into: prefs.into.trim() } : {}) });
      const failed = told.failed ?? [];
      if (failed.length) say.warning({ message: 'Marked done, but not sorted', description: failed[0][1] });
      else if (auto && told.sorted)
        resultToast({
          message: `Sorted as ${here.willBe}`,
          description: [prefs.into.trim(), told.aside ? `${count(told.aside, 'other file')} of it set aside in Duplicates` : ''].filter(Boolean).join(' · '),
          manager: summary.manager,
          reveal: () => page.reveal({ photo: here.id }),
          undo: told.batch ? () => void page.undo(told.batch) : undefined,
        });
      await page.refresh();
      if (shown.current === here.id) onDone(!!(auto && told.sorted));
    } catch (error) {
      refused(error);
    }
  }, [here, auto, prefs.into, summary.manager, page, onDone, stamp]);

  const undone = async () => {
    if (!here) return;
    stamp('plain', 'Not done');
    try {
      await post('/api/done', { photos: [here.id], done: false });
      await page.refresh();
    } catch (error) {
      refused(error);
    }
  };

  useKeys((key, event) => {
    if (event.metaKey || event.ctrlKey) return;
    if (key === 'ArrowRight' || key === 'ArrowLeft') onStep(key === 'ArrowRight' ? 1 : -1);
    else if (key === 'Home' || key === 'End') onStep(key === 'Home' ? -Infinity : Infinity);
    // Enter on a control reached with Tab is the control's; anywhere else it is Done.
    else if (key === 'Enter') {
      if (held(event)) return;
      void done();
    }
    else if (key === 'd') setPrefs({ panel: !prefs.panel });
    else if (key === 'b') setPrefs({ boxes: !prefs.boxes });
    else if (key === 'm') setDrawing((was) => !was);
    else if (key === 't') setDating(true);
    else if (key === 'y' && offered) void act.name([offered.id], offered.suggested!, false, offered.suggestedName ?? '');
    else if (key === 'n' && offered) void act.refuse([offered.id]);
    else if (key === 'Escape') {
      if (drawing) setDrawing(false);
      else if (onEscape) onEscape();
      else return;
    } else return;
    return true;
  }, keys);

  const chips = faces.slice(0, 5);
  const dateSaid = here ? (here.date ? `${here.date}${guessed(here) ? '?' : ''}` : 'Undated') : '';
  return (
    <>
      <div className="relative flex min-h-0 flex-1 gap-3">
        {problem ? (
          <div className="flex min-h-0 flex-1 items-center justify-center stage rounded-lg px-8 text-center text-sm">{problem}</div>
        ) : (
          <Viewer
            id={id}
            photo={here}
            boxes={prefs.boxes}
            ignored={prefs.ignored}
            drawing={drawing}
            lit={lit}
            onLit={setLit}
            onChanged={() => undefined}
            over={mark}
            onDrawn={(box: Box, who, isNew) => {
              setDrawing(false);
              void act.draw(id, box, who, isNew);
            }}
          />
        )}
        {prefs.panel && (
          <aside data-slot="details" aria-label="About this photograph" className="flex w-80 max-w-full shrink-0 flex-col overflow-hidden rounded-lg border bg-card text-card-foreground max-lg:absolute max-lg:inset-y-0 max-lg:right-0 max-lg:z-20 max-lg:shadow-xl">
            <div className="flex items-center justify-between gap-2 border-b px-4 py-2.5">
              <h2 className="text-sm font-semibold">About this photograph</h2>
              <Tip text="Close" keys="D">
                <Button variant="ghost" size="icon-xs" aria-label="Close" onClick={() => setPrefs({ panel: false })}>
                  <X />
                </Button>
              </Tip>
            </div>
            <div className="flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto px-4 py-4">
              <Section
                title={faces.length ? `People in it (${faces.length})` : 'People in it'}
                action={
                  <Button variant="ghost" size="xs" onClick={() => setDrawing(true)} data-slot="panel-draw">
                    <UserRoundPlus />
                    Mark a face
                  </Button>
                }
              >
                {faces.length ? (
                  <ul className="-mx-1 flex flex-col" data-slot="face-list">
                    {faces.map((face) => (
                      <FaceRow key={face.id} face={face} lit={lit === face.id} onLit={setLit} />
                    ))}
                  </ul>
                ) : (
                  <p className="text-xs text-muted-foreground">{!here ? '' : aside.length ? 'Every face found in it was set aside. If one was missed, mark it: drag over it with Shift held.' : 'No faces were found in it. If there is one, mark it: drag over it with Shift held.'}</p>
                )}
                {aside.length > 0 && (
                  <>
                    <button type="button" className="self-start text-xs text-muted-foreground underline-offset-2 rounded-sm outline-none hover:underline focus-visible:underline focus-visible:ring-2 focus-visible:ring-ring" onClick={() => setPrefs({ ignored: !prefs.ignored })}>
                      {prefs.ignored ? 'Hide' : 'Show'} {count(aside.length, 'face')} set aside
                    </button>
                    {prefs.ignored && (
                      <ul className="-mx-1 flex flex-col" data-slot="aside-list">
                        {aside.map((face) => (
                          <FaceRow key={face.id} face={face} lit={lit === face.id} onLit={setLit} />
                        ))}
                      </ul>
                    )}
                  </>
                )}
              </Section>
              <Section title="Sorting">
                {here && (
                  <p className="text-sm" data-slot="will-be">
                    {here.sorted ? (
                      <>
                        Sorted as <span className="font-mono text-xs break-all">{here.name}</span>
                      </>
                    ) : here.willBe ? (
                      <>
                        {here.done ? 'Done. Sorted, it' : 'Sorted, it'} will be <span className="font-mono text-xs break-all">{here.willBe}</span>
                      </>
                    ) : (
                      <span className="text-muted-foreground">Not ready to sort: add its folder again, which gives it a lasting id.</span>
                    )}
                  </p>
                )}
                {here && !here.sorted && here.willBe && (
                  <div className="flex flex-wrap gap-2">
                    {here.done ? (
                      <Button size="xs" variant="outline" onClick={() => void undone()} data-slot="not-done">
                        <Undo2 />
                        Not done after all
                      </Button>
                    ) : null}
                    <Button size="xs" variant="outline" onClick={() => page.act({ kind: 'sort', photos: [here.id] })} data-slot="sort-one">
                      <FolderInput />
                      Sort it now…
                    </Button>
                  </div>
                )}
              </Section>
              <Section title="The file">
                {here && (
                  <>
                    <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5 text-xs" data-slot="facts">
                      <dt className="text-muted-foreground">taken</dt>
                      <dd>
                        {here.date ?? 'undated'}
                        {here.date && <span className="text-muted-foreground">, {SOURCES[here.source ?? ''] ?? ''}</span>}
                      </dd>
                      {here.width && here.height && (
                        <>
                          <dt className="text-muted-foreground">size</dt>
                          <dd className="tabular">
                            {here.width.toLocaleString()} × {here.height.toLocaleString()}
                          </dd>
                        </>
                      )}
                      {here.camera && (
                        <>
                          <dt className="text-muted-foreground">camera</dt>
                          <dd className="break-words">{here.camera}</dd>
                        </>
                      )}
                      {here.photoId && (
                        <>
                          <dt className="text-muted-foreground">id</dt>
                          <dd className="font-mono">{here.photoId}</dd>
                        </>
                      )}
                    </dl>
                    <p className="font-mono text-[11px] break-all text-muted-foreground" data-slot="path">
                      {here.path}
                    </p>
                    <div className="flex flex-wrap gap-2">
                      <Button size="xs" variant="outline" onClick={() => page.reveal({ photo: here.id })}>
                        <FolderOpen />
                        Show in {summary.manager}
                      </Button>
                      <Button size="xs" variant="ghost" onClick={() => page.copyPath(here.path)}>
                        <ClipboardCopy />
                        Copy path
                      </Button>
                    </div>
                  </>
                )}
              </Section>
            </div>
          </aside>
        )}
      </div>

      <div className="flex min-h-10 shrink-0 flex-wrap items-center gap-x-4 gap-y-2" data-slot="photo-bar">
        <div className="flex min-w-0 max-w-[22rem] items-center gap-1">
          <div className="min-w-0">
            <div className="truncate text-sm font-semibold" title={here?.path} data-slot="photo-name">
              {here?.name ?? ' '}
            </div>
            <div className="tabular truncate text-xs text-muted-foreground" data-slot="photo-position">
              {position}
              {here ? ` · ${here.path.slice(0, here.path.lastIndexOf('/')).split('/').slice(-1)[0]}` : ''}
            </div>
          </div>
          <DropdownMenu>
            <Tip text="Show, copy or sort this photograph">
              <DropdownMenuTrigger asChild>
                <Button variant="ghost" size="icon-sm" aria-label="Show, copy or sort this photograph" data-slot="photo-menu" disabled={!here}>
                  <Ellipsis />
                </Button>
              </DropdownMenuTrigger>
            </Tip>
            <DropdownMenuContent align="start" side="top" className="w-72" data-slot="photo-menu-content">
              <DropdownMenuItem onClick={() => here && page.reveal({ photo: here.id })} data-slot="photo-reveal">
                <FolderOpen />
                Show in {summary.manager}
              </DropdownMenuItem>
              <DropdownMenuItem onClick={() => here && page.copyPath(here.path)}>
                <ClipboardCopy />
                Copy path
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem disabled={!here || here.sorted || !here.willBe} onClick={() => here && page.act({ kind: 'sort', photos: [here.id] })} data-slot="photo-sort">
                <FolderInput />
                Sort it into the sorted folder…
              </DropdownMenuItem>
              <DropdownMenuItem disabled={!here?.done || here.sorted} onClick={() => void undone()}>
                <Undo2 />
                Not done after all
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuCheckboxItem checked={prefs.boxes} onCheckedChange={(checked) => setPrefs({ boxes: checked })}>
                Draw the faces on the photograph
                <Kbd className="ms-auto">B</Kbd>
              </DropdownMenuCheckboxItem>
              <DropdownMenuCheckboxItem checked={prefs.ignored} onCheckedChange={(checked) => setPrefs({ ignored: checked })}>
                Show the faces set aside too
              </DropdownMenuCheckboxItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>

        <Popover open={dating} onOpenChange={setDating}>
          <Tip text="When it was taken. Click to say" keys="T">
            <PopoverTrigger asChild>
              <Button variant="outline" size="sm" data-slot="photo-date" disabled={!here} className={cn('tabular', here && guessed(here) && 'text-muted-foreground italic')}>
                <CalendarDays className="not-italic" />
                {dateSaid}
              </Button>
            </PopoverTrigger>
          </Tip>
          <PopoverContent side="top" align="start" className="w-80">
            {here && <DateEditor ids={[here.id]} date={here.date} source={here.source} onDone={() => setDating(false)} />}
          </PopoverContent>
        </Popover>

        <div className="flex min-w-0 items-center gap-1.5" data-slot="photo-people">
          {chips.map((face) => (
            <FaceMenu key={face.id} face={face} side="top">
              <button
                type="button"
                data-chip={face.id}
                onMouseEnter={() => setLit(face.id)}
                onMouseLeave={() => setLit(null)}
                aria-label={`${faceSaid(face)}. Click to say who it is`}
                className={cn(
                  'flex h-8 max-w-40 items-center gap-1.5 rounded-full border bg-background py-0.5 ps-0.5 pe-2.5 text-xs outline-none transition-colors hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring',
                  !face.name && face.suggestedName && 'border-dashed border-warning',
                  !face.name && !face.suggestedName && 'border-dashed text-muted-foreground',
                  lit === face.id && 'bg-muted',
                )}
              >
                <FaceThumb id={face.id} round className="size-6.5" />
                <span className="truncate">{face.name ? face.name.split(' ')[0] : face.suggestedName ? `${face.suggestedName.split(' ')[0]}?` : '?'}</span>
              </button>
            </FaceMenu>
          ))}
          {faces.length > chips.length && (
            <Button variant="ghost" size="xs" onClick={() => setPrefs({ panel: true })}>
              +{faces.length - chips.length}
            </Button>
          )}
          {offered && (
            <span className="flex items-center gap-1 text-xs text-muted-foreground max-xl:hidden" data-slot="offer-keys">
              <Kbd>Y</Kbd> yes <Kbd>N</Kbd> no
            </span>
          )}
        </div>

        <span className="grow" />

        <div className="flex items-center gap-1">
          <Tip text={drawing ? 'Drag over the face now' : 'Mark a face it missed'} keys="M">
            <Button variant={drawing ? 'secondary' : 'ghost'} size="icon-sm" aria-label="Mark a face it missed" aria-pressed={drawing} data-slot="draw-face" disabled={!here} onClick={() => setDrawing((was) => !was)}>
              <ScanFace />
            </Button>
          </Tip>
          <Tip text="The people in it, how it will be sorted, and the file" keys="D">
            <Button variant={prefs.panel ? 'secondary' : 'ghost'} size="icon-sm" aria-label="About this photograph" aria-pressed={prefs.panel} data-slot="details-button" onClick={() => setPrefs({ panel: !prefs.panel })}>
              <PanelRight />
            </Button>
          </Tip>
          {here?.sorted ? (
            <Badge variant="success" size="lg" className="ms-1 gap-1" data-slot="photo-sorted">
              <CheckCheck className="size-3.5" />
              Sorted
            </Badge>
          ) : (
            <Tip
              text={
                !here?.willBe
                  ? 'Not ready: add its folder again, which gives it a lasting id'
                  : here.done
                    ? auto
                      ? `Done. Sort it now as ${here.willBe}`
                      : 'Done: gone through, and waiting to be sorted. Click to take that back'
                    : auto
                      ? `Gone through: sort it now as ${here.willBe}`
                      : `Gone through: its faces named or set aside. Sorted, it will be ${here.willBe}`
              }
              keys="Enter"
            >
              <Button variant={here?.done ? 'secondary' : 'default'} size="sm" className="ms-1" data-slot="photo-done" data-done={here?.done ? '' : undefined} disabled={!here?.willBe} onClick={() => void (here?.done && !auto ? undone() : done())}>
                <Check />
                {here?.done ? (auto ? 'Sort it' : 'Done') : 'Done'}
              </Button>
            </Tip>
          )}
        </div>
      </div>
    </>
  );
}
