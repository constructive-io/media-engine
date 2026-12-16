import { Badge } from '@constructive-io/ui/badge';
import { Button } from '@constructive-io/ui/button';
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from '@constructive-io/ui/dropdown-menu';
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@constructive-io/ui/empty';
import { Kbd } from '@constructive-io/ui/kbd';
import { Spinner } from '@constructive-io/ui/spinner';
import { Check, ChevronDown, Copy as CopyIcon, FolderCog, Maximize2, ScanSearch, Split, Star, Trash2, Undo2 } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';

import { get, post, said } from '../shared/api';
import { cn } from '../shared/cn';
import { Tip } from '../view/bits';
import { resultToast, say } from '../view/result';
import { asking } from './Cards';
import { Count } from './bits';
import { SectionTools, enterIsFree, asideOf, refused, useKeys, usePage } from './state';
import { type AlikeSet, type Kept, count, size, thumb } from './types';

/**
 * Photographs that are one picture kept more than once: each set side by side, the best copy starred and why. The
 * copy to keep is clicked; keeping it gives it every name, date and done mark of the others, which are set aside.
 */
export function AlikeSection() {
  const page = usePage();
  const { summary, prefs } = page;
  const [sets, setSets] = useState<AlikeSet[] | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [focus, setFocus] = useState(0);
  const [keep, setKeep] = useState<Map<number, string>>(new Map());
  const list = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let stale = false;
    get<AlikeSet[]>('/api/alike')
      .then((told) => {
        if (stale) return;
        setSets(told);
        setProblem(null);
      })
      .catch((error) => !stale && setProblem(said(error)));
    return () => {
      stale = true;
    };
  }, [page.version]);
  useEffect(() => {
    if (sets && focus >= sets.length && sets.length) setFocus(sets.length - 1);
  }, [sets, focus]);
  useEffect(() => {
    list.current?.querySelector(`[data-set-at="${focus}"]`)?.scrollIntoView({ block: 'nearest' });
  }, [focus]);

  const keeperOf = useCallback((set: AlikeSet) => (set.copies.some((copy) => copy.id === keep.get(set.number)) ? keep.get(set.number)! : set.best), [keep]);

  const settle = useCallback(
    async (set: AlikeSet) => {
      const keeper = keeperOf(set);
      const aside = asideOf(prefs);
      const trash = prefs.asideTo === 'trash' && summary.trash;
      // Asked about on a card, unless told on one not to ask again while the page is open.
      if (asking.keep || !(trash || aside)) return page.act({ kind: 'keep', set, keeper });
      try {
        const done = await post<Kept>('/api/alike/keep', { keeper, others: set.copies.map((copy) => copy.id).filter((id) => id !== keeper), ...(trash ? { trash: true } : { aside }) });
        resultToast({
          message: `Kept one copy: ${count(done.files, 'file')} ${trash ? 'in the Trash' : 'set aside'}`,
          description: [trash ? '' : aside, done.names ? `${count(done.names, 'name')} carried over` : ''].filter(Boolean).join(' · ') || undefined,
          problems: done.failed.map(([file, why]) => `${file.slice(file.lastIndexOf('/') + 1)}: ${why}`),
          manager: summary.manager,
          reveal: !trash && done.files ? () => page.reveal({ path: aside }) : undefined,
          undo: done.batch && done.files ? () => void page.undo(done.batch!) : undefined,
        });
        await page.refresh();
      } catch (error) {
        refused(error);
      }
    },
    [keeperOf, prefs, summary.trash, summary.manager, page],
  );

  const apart = useCallback(
    async (set: AlikeSet) => {
      try {
        await post('/api/alike/different', { photos: set.copies.map((copy) => copy.id) });
        say.success({ message: 'Kept apart', description: 'They are different photographs, and are not asked about again.' });
        await page.refresh();
      } catch (error) {
        refused(error);
      }
    },
    [page],
  );

  useKeys((key, event) => {
    if (event.metaKey || event.ctrlKey || !sets?.length) return;
    const set = sets[focus];
    if (!set) return;
    if (/^[1-9]$/.test(key) && set.copies[Number(key) - 1]) setKeep((was) => new Map(was).set(set.number, set.copies[Number(key) - 1].id));
    else if (key === 'Enter' && enterIsFree(event)) void settle(set);
    else if (key === 'k') void apart(set);
    else if (key === 'ArrowDown') setFocus((at) => Math.min(at + 1, sets.length - 1));
    else if (key === 'ArrowUp') setFocus((at) => Math.max(at - 1, 0));
    else return;
    return true;
  }, !page.covered);

  const sure = (sets ?? []).filter((set) => set.sure && !set.differ);
  const looking = page.job?.running && page.job.what === 'alike';
  const find = () => void page.start({ what: 'alike' });

  const tools = (
    <SectionTools>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="outline" size="sm" data-slot="alike-menu">
            <CopyIcon />
            Look-alikes
            <ChevronDown className="opacity-60" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-80" data-slot="alike-menu-content">
          <DropdownMenuItem disabled={!!page.job?.running} onClick={find} data-slot="menu-find">
            <ScanSearch />
            Look for look-alikes
          </DropdownMenuItem>
          <DropdownMenuItem disabled={!sure.length} onClick={() => page.act({ kind: 'keep-sure', sets: sure })} data-slot="menu-keep-sure">
            <Star />
            Keep the best of every sure set…
            <Count>{sure.length.toLocaleString()} sure</Count>
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem onClick={() => page.act({ kind: 'empty' })} data-slot="menu-empty">
            <Trash2 />
            Empty the duplicates folder…
          </DropdownMenuItem>
          <DropdownMenuItem onClick={() => page.act({ kind: 'undo', batch: null })}>
            <Undo2 />
            Put back the last batch…
          </DropdownMenuItem>
          <DropdownMenuItem onClick={() => page.act({ kind: 'folders' })}>
            <FolderCog />
            Where the other copies go…
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </SectionTools>
  );

  if (problem)
    return (
      <>
        {tools}
        <p className="text-sm text-destructive">{problem}</p>
      </>
    );
  if (!sets)
    return (
      <>
        {tools}
        <div className="flex items-center gap-2 text-sm text-muted-foreground">
          <Spinner decorative /> Reading the look-alikes
        </div>
      </>
    );
  if (!sets.length)
    return (
      <>
        {tools}
        <div className="flex min-h-0 flex-1 items-center justify-center rounded-lg border border-dashed">
          <Empty data-slot="empty-alike">
            <EmptyHeader>
              <EmptyMedia variant="icon">
                <CopyIcon />
              </EmptyMedia>
              <EmptyTitle>No look-alikes waiting</EmptyTitle>
              <EmptyDescription>
                A print scanned twice, a smaller copy made to send, a picture saved again: the files differ, so they are found by how they look. Looking goes through every photograph once, which takes a minute or two for a large collection.
              </EmptyDescription>
            </EmptyHeader>
            <EmptyContent>
              <Button size="sm" onClick={find} disabled={!!page.job?.running} data-slot="empty-find">
                {looking ? <Spinner decorative /> : <ScanSearch />}
                {looking ? 'Looking…' : 'Look for look-alikes'}
              </Button>
            </EmptyContent>
          </Empty>
        </div>
      </>
    );

  return (
    <>
      {tools}
      <div className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
        <span className="tabular">
          {count(sets.length, 'set')}, {sure.length.toLocaleString()} sure. Click the copy to keep; ★ is the one suggested.
        </span>
        <span className="flex flex-wrap items-center gap-x-3 gap-y-1 max-lg:hidden">
          <span className="flex items-center gap-1">
            <Kbd>1</Kbd>–<Kbd>9</Kbd> choose
          </span>
          <span className="flex items-center gap-1">
            <Kbd>Enter</Kbd> keep it
          </span>
          <span className="flex items-center gap-1">
            <Kbd>K</Kbd> not the same
          </span>
          <span className="flex items-center gap-1">
            <Kbd>↑</Kbd>
            <Kbd>↓</Kbd> move
          </span>
        </span>
      </div>
      <div ref={list} className="-mx-1 flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto px-1 pb-1" data-slot="alike">
        {sets.map((set, at) => {
          const keeper = keeperOf(set);
          return (
            <article
              key={set.number}
              data-set={set.number}
              data-set-at={at}
              data-focus={at === focus ? '' : undefined}
              onMouseDown={() => setFocus(at)}
              className={cn('flex flex-col gap-3 rounded-lg border bg-card p-3', at === focus && 'border-primary ring-2 ring-primary/40')}
            >
              <header className="flex flex-wrap items-center gap-x-3 gap-y-2">
                <span className="text-sm font-semibold">{count(set.copies.length, 'copy', 'copies')}</span>
                <Badge variant={set.sure ? 'success' : 'secondary'} size="sm">
                  {set.sure ? 'sure' : 'maybe'}
                </Badge>
                {set.differ && (
                  <Badge variant="warning" size="sm" title="A caption, a crop or writing may be on one of them: look before choosing">
                    they differ a little
                  </Badge>
                )}
                <span className="grow" />
                <Tip text="Different photographs: keep them all, and do not ask again" keys="K">
                  <Button size="sm" variant="ghost" onClick={() => void apart(set)} data-slot="set-apart">
                    <Split />
                    Not the same photo
                  </Button>
                </Tip>
                <Tip text="Keep the chosen copy; the others are set aside" keys="Enter">
                  <Button size="sm" onClick={() => void settle(set)} data-slot="set-keep">
                    <Check />
                    Keep the chosen one…
                  </Button>
                </Tip>
              </header>
              <div className="flex gap-3 overflow-x-auto pb-1">
                {set.copies.map((copy, n) => {
                  const kept = copy.id === keeper;
                  return (
                    <div key={copy.id} className="group/copy relative w-52 shrink-0">
                      <button
                        type="button"
                        aria-pressed={kept}
                        aria-label={`Copy ${n + 1}: ${copy.name}${kept ? ', the one to keep' : ''}`}
                        data-copy={copy.id}
                        data-kept={kept ? '' : undefined}
                        title={copy.path}
                        onClick={() => {
                          setKeep((was) => new Map(was).set(set.number, copy.id));
                          setFocus(at);
                        }}
                        onDoubleClick={() => page.look(set.copies.map((one) => one.id), n)}
                        className={cn('flex w-full flex-col gap-1.5 rounded-lg border p-2 text-left outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring', kept ? 'border-success bg-success/10' : 'hover:bg-muted/60')}
                      >
                        <span className="relative block">
                          <img alt="" loading="lazy" decoding="async" src={thumb(copy.id)} className={cn('aspect-[4/3] w-full rounded-md bg-black/90 object-contain', !kept && 'opacity-80')} />
                          <span className="tabular absolute top-1 left-1 flex size-5 items-center justify-center rounded-sm bg-black/65 text-[11px] font-semibold text-white">{n + 1}</span>
                          {kept && (
                            <span className="absolute right-1 bottom-1 flex items-center gap-1 rounded-sm bg-success px-1.5 text-[11px] leading-5 font-medium text-white">
                              <Check className="size-3" strokeWidth={3} /> keep
                            </span>
                          )}
                        </span>
                        <span className="flex items-center gap-1 text-sm font-medium">
                          {copy.id === set.best && <Star className="size-3.5 shrink-0 fill-warning text-warning" aria-label="The copy suggested" />}
                          <span className="min-w-0 truncate">{copy.name}</span>
                        </span>
                        <span className="tabular text-xs text-muted-foreground">
                          {copy.width.toLocaleString()} × {copy.height.toLocaleString()} · {size(copy.bytes)}
                          {copy.date ? ` · ${copy.date}` : ''}
                          {copy.named ? ` · ${copy.named} named` : ''}
                          {copy.sorted ? ' · sorted' : ''}
                        </span>
                        <span className="line-clamp-2 min-h-8 text-xs text-muted-foreground">{copy.reasons.join(', ')}</span>
                      </button>
                      <button
                        type="button"
                        aria-label="Look at it large"
                        title="Look at it large (double-click)"
                        onClick={() => page.look(set.copies.map((one) => one.id), n)}
                        className="absolute top-3 right-3 flex size-6 items-center justify-center rounded-sm bg-black/65 text-white opacity-0 outline-none transition-opacity group-hover/copy:opacity-100 focus-visible:opacity-100"
                      >
                        <Maximize2 className="size-3.5" />
                      </button>
                    </div>
                  );
                })}
              </div>
            </article>
          );
        })}
      </div>
    </>
  );
}
