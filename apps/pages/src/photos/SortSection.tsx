import { Button } from '@constructive-io/ui/button';
import { Checkbox } from '@constructive-io/ui/checkbox';
import { DropdownMenu, DropdownMenuContent, DropdownMenuGroup, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from '@constructive-io/ui/dropdown-menu';
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@constructive-io/ui/empty';
import { Spinner } from '@constructive-io/ui/spinner';
import { ToggleGroup, ToggleGroupItem } from '@constructive-io/ui/toggle-group';
import { ArrowRight, Check, ChevronDown, FolderCog, FolderInput, FolderOpen, ListChecks, PartyPopper, Undo2 } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';

import { get, post, said } from '../shared/api';
import { cn } from '../shared/cn';
import { Tip } from '../view/bits';
import { say } from '../view/result';
import { Count } from './bits';
import { SectionTools, letGo, refused, useKeys, usePage } from './state';
import { type SortKind, type SortState, count, thumb } from './types';

const LISTS: { kind: SortKind; label: string; hint: string; empty: string }[] = [
  { kind: 'ready', label: 'Ready', hint: 'Every clear face named or set aside, and at least one named: ready to mark done', empty: 'Nothing is ready and waiting. A photograph is ready once every clear face in it is named or set aside.' },
  { kind: 'done', label: 'Done, not sorted', hint: 'Marked done, waiting to be moved into the sorted folder', empty: 'Nothing is done and waiting to be sorted.' },
  { kind: 'facesLeft', label: 'Faces left', hint: 'A clear face in it is still to name or set aside', empty: 'No photograph has a clear face left to name.' },
  { kind: 'undated', label: 'No date', hint: 'Nothing but the file’s own date says when it was taken', empty: 'Every photograph left has a date.' },
];

/**
 * A pile turned into a collection: what is ready, what is done, and what is still in the way, each photograph with
 * the name sorting would give it. What is chosen is marked done or sorted; nothing moves before a card says where.
 */
export function SortSection() {
  const page = usePage();
  const { summary, prefs } = page;
  const [kind, setKind] = useState<SortKind>(() => (summary.sorting.ready ? 'ready' : summary.sorting.done ? 'done' : 'ready'));
  const [state, setState] = useState<SortState | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [chosen, setChosen] = useState<Set<string>>(new Set());

  useEffect(() => {
    let stale = false;
    get<SortState>('/api/sort', { kind })
      .then((told) => {
        if (stale) return;
        setState(told);
        setProblem(null);
        setChosen((was) => {
          const still = new Set(told.list.filter((row) => was.has(row.id)).map((row) => row.id));
          return still.size === was.size ? was : still;
        });
      })
      .catch((error) => !stale && setProblem(said(error)));
    return () => {
      stale = true;
    };
  }, [kind, page.version]);

  const rows = state?.list ?? [];
  const ids = useMemo(() => rows.map((row) => row.id), [rows]);
  const counts = state ?? summary.sorting;
  const picked = [...chosen];
  const all = rows.length > 0 && chosen.size === rows.length;

  const mark = async () => {
    try {
      const told = await post<{ done: number }>('/api/done', { photos: picked });
      say.success({ message: `${count(told.done, 'photograph')} marked done`, description: 'Waiting under Done, not sorted.' });
      setChosen(new Set());
      await page.refresh();
    } catch (error) {
      refused(error);
    }
  };

  useKeys((key, event) => {
    if ((event.metaKey || event.ctrlKey) && key === 'a') {
      setChosen(new Set(ids));
      return true;
    }
    if (key === 'Escape' && chosen.size) {
      setChosen(new Set());
      return true;
    }
  }, !page.covered);

  const list = LISTS.find((one) => one.kind === kind)!;
  const allSorted = counts.photos > 0 && counts.unsorted === 0;
  return (
    <>
      <SectionTools>
        <Tip text={prefs.into.trim() ? `Sorted photographs go into ${prefs.into.trim()}` : 'Say where sorted photographs go'} side="bottom">
          <Button variant="outline" size="sm" onClick={() => page.act({ kind: 'folders' })} data-slot="sorted-folder" aria-label="The sorted folder" className="max-w-48">
            <FolderCog />
            <span className="truncate [direction:rtl] max-sm:hidden">
              <bdi>{prefs.into.trim() ? prefs.into.trim().replace(/\/+$/, '').split('/').slice(-2).join('/') : 'Set the sorted folder…'}</bdi>
            </span>
          </Button>
        </Tip>
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="outline" size="sm" data-slot="sort-menu">
              <ListChecks />
              Sort
              <ChevronDown className="opacity-60" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-80" data-slot="sort-menu-content">
            <DropdownMenuGroup>
              <DropdownMenuLabel>Everything at once</DropdownMenuLabel>
              <DropdownMenuItem onClick={() => page.act({ kind: 'ready' })} data-slot="menu-ready">
                <Check />
                Mark every ready photograph done…
                <Count>{counts.ready.toLocaleString()} ready</Count>
              </DropdownMenuItem>
              <DropdownMenuItem onClick={() => page.act({ kind: 'sort', photos: null })} data-slot="menu-sort-all">
                <FolderInput />
                Sort everything done…
                <Count>{counts.done.toLocaleString()} done</Count>
              </DropdownMenuItem>
            </DropdownMenuGroup>
            <DropdownMenuSeparator />
            <DropdownMenuItem onClick={() => page.act({ kind: 'undo', batch: null })} data-slot="menu-undo">
              <Undo2 />
              Put back the last batch…
            </DropdownMenuItem>
            <DropdownMenuItem disabled={!prefs.into.trim()} onClick={() => page.reveal({ path: prefs.into.trim() })}>
              <FolderOpen />
              Show the sorted folder in {summary.manager}
            </DropdownMenuItem>
            <DropdownMenuItem onClick={() => page.act({ kind: 'folders' })}>
              <FolderCog />
              Folders and sorting…
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </SectionTools>

      <div className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-2">
        <ToggleGroup
          variant="outline"
          size="sm"
          value={[kind]}
          aria-label="Which photographs"
          onClick={letGo}
          onValueChange={(values: string[]) => {
            if (!values[0]) return;
            setKind(values[0] as SortKind);
            setChosen(new Set());
          }}
          className="flex-wrap justify-start"
        >
          {LISTS.map((one) => (
            <ToggleGroupItem key={one.kind} value={one.kind} data-list={one.kind} title={one.hint}>
              {one.label}
              <span className="tabular text-xs text-muted-foreground">{counts[one.kind].toLocaleString()}</span>
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
        <span className="tabular text-xs text-muted-foreground" data-slot="sort-counts">
          {counts.sorted.toLocaleString()} sorted · {counts.unsorted.toLocaleString()} still to sort
          {counts.duplicates ? ` · ${count(counts.duplicates, 'other file')} of the same photographs` : ''}
        </span>
      </div>

      {problem ? (
        <p className="text-sm text-destructive">{problem}</p>
      ) : !state ? (
        <div className="flex items-center gap-2 text-sm text-muted-foreground">
          <Spinner decorative /> Reading how far the collection is
        </div>
      ) : !rows.length ? (
        <div className="flex min-h-0 flex-1 items-center justify-center rounded-lg border border-dashed">
          <Empty data-slot="empty-sort">
            <EmptyHeader>
              <EmptyMedia variant="icon">{allSorted ? <PartyPopper /> : <ListChecks />}</EmptyMedia>
              <EmptyTitle>{allSorted ? 'Everything is sorted' : counts.photos ? 'Nothing here' : 'No photographs yet'}</EmptyTitle>
              <EmptyDescription>
                {allSorted ? `All ${count(counts.photos, 'photograph')} are in the sorted folder.` : counts.photos ? list.empty : 'Add a folder of photographs, name who is in them, and this is where they are sorted from.'}
              </EmptyDescription>
            </EmptyHeader>
            {!allSorted && kind === 'ready' && counts.done > 0 ? (
              <EmptyContent>
                <Button size="sm" onClick={() => page.act({ kind: 'sort', photos: null })}>
                  Sort the {counts.done.toLocaleString()} done…
                </Button>
              </EmptyContent>
            ) : !allSorted && (kind === 'ready' || kind === 'done') && counts.facesLeft > 0 ? (
              <EmptyContent>
                <span className="text-sm text-muted-foreground">{count(counts.facesLeft, 'photograph')} still {counts.facesLeft === 1 ? 'has' : 'have'} a face to name or set aside.</span>
                <Button size="sm" variant="outline" onClick={() => page.go('faces', undefined, 'groups')} data-slot="empty-name-faces">
                  Name faces
                </Button>
              </EmptyContent>
            ) : null}
          </Empty>
        </div>
      ) : (
        <div className="min-h-0 flex-1 overflow-y-auto rounded-lg border" data-slot="sort-list">
          <div className="sticky top-0 z-10 flex h-10 items-center gap-3 border-b bg-card px-3 text-xs text-muted-foreground">
            <Checkbox checked={all} indeterminate={chosen.size > 0 && !all} onCheckedChange={(checked) => setChosen(checked === true ? new Set(ids) : new Set())} aria-label="Select all" data-slot="sort-all" />
            <span className="w-12 shrink-0" />
            <span className="min-w-0 flex-1">Now</span>
            <span className="w-4 shrink-0" />
            <span className="min-w-0 flex-[1.4]">Sorted, it will be</span>
          </div>
          <ul>
            {rows.map((row, at) => {
              const on = chosen.has(row.id);
              return (
                <li key={row.id} data-row={row.id} data-selected={on ? '' : undefined} className={cn('flex items-center gap-3 border-b px-3 py-1.5 last:border-b-0', on && 'bg-primary/5')}>
                  <Checkbox
                    checked={on}
                    aria-label={`Select ${row.name}`}
                    onCheckedChange={(checked) =>
                      setChosen((was) => {
                        const next = new Set(was);
                        if (checked === true) next.add(row.id);
                        else next.delete(row.id);
                        return next;
                      })
                    }
                  />
                  <button type="button" className="shrink-0 rounded-md outline-none focus-visible:ring-2 focus-visible:ring-ring" title="Open the photograph" aria-label={`Open ${row.name}`} onClick={() => page.look(ids, at)}>
                    <img alt="" loading="lazy" decoding="async" src={thumb(row.id)} className="size-12 rounded-md bg-black/90 object-cover" />
                  </button>
                  <span className="min-w-0 flex-1 truncate text-sm" title={row.path}>
                    {row.name}
                  </span>
                  <ArrowRight className="size-4 shrink-0 text-muted-foreground" />
                  <span className={cn('min-w-0 flex-[1.4] truncate font-mono text-xs', !row.dated && 'text-muted-foreground')} title={row.willBe}>
                    {row.willBe}
                  </span>
                </li>
              );
            })}
          </ul>
        </div>
      )}

      {chosen.size > 0 && (
        <div className="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-2 rounded-lg border bg-card px-3 py-2" data-slot="sort-bar">
          <span className="text-sm font-semibold">{chosen.size.toLocaleString()} selected</span>
          {kind !== 'done' && (
            <Tip text="Gone through: nothing moves until they are sorted">
              <Button variant="outline" size="sm" onClick={() => void mark()} data-slot="sort-mark">
                <Check />
                Mark done
              </Button>
            </Tip>
          )}
          <span className="grow" />
          <Button size="sm" onClick={() => page.act({ kind: 'sort', photos: picked })} data-slot="sort-selected">
            <FolderInput />
            Sort {chosen.size.toLocaleString()} into the sorted folder…
          </Button>
          <Button variant="ghost" size="sm" onClick={() => setChosen(new Set())}>
            Deselect
          </Button>
        </div>
      )}
    </>
  );
}
