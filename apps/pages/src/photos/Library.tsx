import { Badge } from '@constructive-io/ui/badge';
import { Button } from '@constructive-io/ui/button';
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@constructive-io/ui/empty';
import { Input } from '@constructive-io/ui/input';
import { Label } from '@constructive-io/ui/label';
import { Popover, PopoverContent, PopoverTrigger } from '@constructive-io/ui/popover';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@constructive-io/ui/select';
import { Slider } from '@constructive-io/ui/slider';
import { Spinner } from '@constructive-io/ui/spinner';
import { Switch } from '@constructive-io/ui/switch';
import { ToggleGroup, ToggleGroupItem } from '@constructive-io/ui/toggle-group';
import { CalendarDays, Check, FolderInput, FolderPlus, Grid3x3, Image, ListFilter, Undo2, X } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';

import { post } from '../shared/api';
import { Tip } from '../view/bits';
import { say } from '../view/result';
import { DateEditor, PhotoPane } from './PhotoPane';
import { PhotoGrid, PhotoStrip } from './lists';
import { SectionTools, letGo, enterIsFree, refused, useKeys, usePage, usePhotoList } from './state';
import { type Filters, NO_FILTERS, count } from './types';

/** The filters that are on, each in words. */
function active(filters: Filters, who: string | undefined): { key: keyof Filters; label: string }[] {
  const out: { key: keyof Filters; label: string }[] = [];
  if (filters.unnamed) out.push({ key: 'unnamed', label: 'Faces to name' });
  if (filters.undated) out.push({ key: 'undated', label: 'Undated' });
  if (filters.unsorted) out.push({ key: 'unsorted', label: 'Not sorted yet' });
  if (filters.who) out.push({ key: 'who', label: `With ${who ?? 'one person'}` });
  if (filters.year) out.push({ key: 'year', label: `Taken in ${filters.year}` });
  if (filters.folder.trim()) out.push({ key: 'folder', label: `Path has “${filters.folder.trim()}”` });
  return out;
}

function Toggle({ label, hint, checked, onChange, slot }: { label: string; hint: string; checked: boolean; onChange(checked: boolean): void; slot: string }) {
  return (
    <label className="flex cursor-pointer items-start justify-between gap-3">
      <span className="text-sm">
        {label}
        <span className="block text-xs text-muted-foreground">{hint}</span>
      </span>
      <Switch checked={checked} onCheckedChange={onChange} data-filter={slot} className="mt-0.5" />
    </label>
  );
}

/**
 * Every photograph in the order it was taken: one at a time with the rest in a row under it, or all of them in a
 * grid. What is shown is narrowed with one button; what is said of a photograph is said on it.
 */
export function Library({ filters, onFilters }: { filters: Filters; onFilters(filters: Filters): void }) {
  const page = usePage();
  const { prefs, setPrefs, summary, names } = page;
  const list = usePhotoList(filters, page.version);
  const total = list.total ?? 0;
  const [asked, setIndex] = useState(0);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [filtering, setFiltering] = useState(false);
  const [dating, setDating] = useState(false);
  const [folder, setFolder] = useState(filters.folder);
  const anchor = useRef(0);
  const columns = useRef(1);
  const view = prefs.view;

  // Other filters: the list starts again from its first photograph, with nothing chosen.
  const key = JSON.stringify(filters);
  const was = useRef(key);
  useEffect(() => {
    if (was.current === key) return;
    was.current = key;
    setIndex(0);
    setSelected(new Set());
    anchor.current = 0;
    setFolder(filters.folder);
  }, [key, filters.folder]);

  // What is typed to match a path is asked for a moment after the last key.
  useEffect(() => {
    if (folder === filters.folder) return;
    const timer = window.setTimeout(() => onFilters({ ...filters, folder }), 300);
    return () => window.clearTimeout(timer);
  }, [folder, filters, onFilters]);

  // The list got shorter (a photograph sorted out of it): the one shown is the one now in its place.
  useEffect(() => {
    if (list.total != null && asked >= list.total && list.total > 0) setIndex(list.total - 1);
  }, [list.total, asked]);

  // A date or a name can change where a photograph is in the list. The one being looked at stays the one shown:
  // it is followed to its new place, unless it has left the list, when the one now in its place is shown.
  const shown = useRef<{ id: string; index: number } | null>(null);
  let index = Math.min(asked, Math.max(total - 1, 0));
  let row = list.at(index);
  if (row && shown.current && shown.current.index === asked && shown.current.id !== row.id) {
    const to = list.find(shown.current.id);
    if (to != null) [index, row] = [to, list.at(to)];
  }
  const here = row?.id;
  useEffect(() => {
    if (!here) return;
    shown.current = { id: here, index };
    if (index !== asked) setIndex(index);
  }, [here, index, asked]);
  const step = useCallback((by: number) => setIndex((at) => Math.max(0, Math.min(total - 1, at + by))), [total]);

  const choose = useCallback(
    async (to: number, how: 'one' | 'range' | 'toggle') => {
      const on = list.at(to);
      if (!on) return;
      if (how === 'range') {
        const [from, until] = [Math.min(anchor.current, to), Math.max(anchor.current, to)];
        const held: string[] = [];
        for (let at = from; at <= until; at += 1) {
          const one = list.at(at);
          if (!one) break;
          held.push(one.id);
        }
        // What is between has not all been shown yet: the engine says which they are.
        const ids = held.length === until - from + 1 ? held : (await list.ids()).slice(from, until + 1);
        setSelected(new Set(ids));
      } else if (how === 'toggle') {
        setSelected((before) => {
          const next = new Set(before);
          if (next.has(on.id)) next.delete(on.id);
          else next.add(on.id);
          return next;
        });
        anchor.current = to;
      } else {
        setSelected(new Set([on.id]));
        anchor.current = to;
      }
      setIndex(to);
    },
    [list],
  );
  const open = useCallback(
    (to: number) => {
      setIndex(to);
      setPrefs({ view: 'one' });
    },
    [setPrefs],
  );
  const toGrid = () => {
    if (row) {
      setSelected((before) => (before.size > 1 && before.has(row.id) ? before : new Set([row.id])));
      anchor.current = index;
    }
    setPrefs({ view: 'grid' });
  };
  const setColumns = useCallback((n: number) => void (columns.current = n), []);
  const selectAll = async () => {
    try {
      setSelected(new Set(await list.ids()));
    } catch (error) {
      refused(error);
    }
  };

  const ids = [...selected];
  const mark = async (done: boolean) => {
    try {
      const told = await post<{ done: number }>('/api/done', { photos: ids, done });
      say.success({ message: `${count(told.done, 'photograph')} ${done ? 'marked done' : 'no longer marked done'}` });
      await page.refresh();
    } catch (error) {
      refused(error);
    }
  };

  useKeys((key, event) => {
    if ((event.metaKey || event.ctrlKey) && key === 'a' && view === 'grid') {
      void selectAll();
      return true;
    }
    if (event.metaKey || event.ctrlKey) return;
    if (key === 'g') view === 'grid' ? open(index) : toGrid();
    else if (key === 'f') setFiltering(true);
    else if (view !== 'grid') return;
    else if (key.startsWith('Arrow')) {
      const by = key === 'ArrowRight' ? 1 : key === 'ArrowLeft' ? -1 : key === 'ArrowDown' ? columns.current : -columns.current;
      void choose(Math.max(0, Math.min(total - 1, index + by)), event.shiftKey ? 'range' : 'one');
    } else if (key === 'Enter' && enterIsFree(event)) open(index);
    else if (key === 'Escape' && selected.size > 1) setSelected(new Set(row ? [row.id] : []));
    else return;
    return true;
  }, !page.covered);

  const who = names.find((one) => one.id === filters.who)?.name;
  const on = active(filters, who);
  const set = <K extends keyof Filters>(name: K, value: Filters[K]) => onFilters({ ...filters, [name]: value });
  const people = names.filter((one) => one.faces > 0);
  const years = summary.years.filter((one): one is [number, number] => one[0] != null);

  const tools = (
    <SectionTools>
      <Popover open={filtering} onOpenChange={setFiltering}>
        <PopoverTrigger asChild>
          <Button variant="outline" size="sm" data-slot="filter-button" aria-label="Filter" title="Narrow what is shown (F)">
            <ListFilter />
            <span className="max-lg:hidden">Filter</span>
            {on.length > 0 && (
              <Badge variant="default" size="sm" className="-me-1">
                {on.length}
              </Badge>
            )}
          </Button>
        </PopoverTrigger>
        <PopoverContent align="end" className="flex w-[22rem] max-w-[calc(100vw-1.5rem)] flex-col gap-3.5" data-slot="filters">
          <Toggle label="Faces to name" hint="A clear face nobody has named or set aside" checked={filters.unnamed} onChange={(value) => set('unnamed', value)} slot="unnamed" />
          <Toggle label="Undated" hint="No date, or only the file’s own, which is a guess" checked={filters.undated} onChange={(value) => set('undated', value)} slot="undated" />
          <Toggle label="Not sorted yet" hint="Everything still to go into the sorted folder" checked={filters.unsorted} onChange={(value) => set('unsorted', value)} slot="unsorted" />
          <div className="grid grid-cols-2 gap-3">
            <div className="flex flex-col gap-1.5">
              <Label className="text-xs text-muted-foreground">Who is in it</Label>
              <Select value={filters.who || 'anyone'} onValueChange={(value) => set('who', value === 'anyone' ? '' : (value as string))}>
                <SelectTrigger size="sm" aria-label="Who is in it" data-filter="who">
                  <SelectValue>{(value: string) => (value === 'anyone' ? 'Anyone' : (names.find((one) => one.id === value)?.name ?? 'Anyone'))}</SelectValue>
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="anyone">Anyone</SelectItem>
                  {people.map((one) => (
                    <SelectItem key={one.id} value={one.id}>
                      {one.name} <span className="text-muted-foreground">({one.faces})</span>
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="flex flex-col gap-1.5">
              <Label className="text-xs text-muted-foreground">Year taken</Label>
              <Select value={filters.year || 'any'} onValueChange={(value) => set('year', value === 'any' ? '' : (value as string))}>
                <SelectTrigger size="sm" aria-label="Year taken" data-filter="year">
                  <SelectValue>{(value: string) => (value === 'any' ? 'Any year' : value)}</SelectValue>
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="any">Any year</SelectItem>
                  {years.map(([year, n]) => (
                    <SelectItem key={year} value={String(year)}>
                      {year} <span className="text-muted-foreground">({n.toLocaleString()})</span>
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="filter-folder" className="text-xs text-muted-foreground">
              Folder or file name
            </Label>
            <Input id="filter-folder" size="sm" placeholder="part of a path" autoComplete="off" spellCheck={false} value={folder} onChange={(event) => setFolder(event.target.value)} />
          </div>
          <Button variant="ghost" size="sm" disabled={!on.length} onClick={() => onFilters(NO_FILTERS)} className="self-end">
            Clear all filters
          </Button>
        </PopoverContent>
      </Popover>
      <ToggleGroup
        variant="outline"
        size="sm"
        value={[view]}
        aria-label="One photograph, or all of them"
        onClick={letGo}
        onValueChange={(values: string[]) => {
          if (values[0] === 'grid') toGrid();
          else if (values[0] === 'one') setPrefs({ view: 'one' });
          (document.activeElement as HTMLElement | null)?.blur();
        }}
      >
        <ToggleGroupItem value="one" aria-label="One photograph at a time" title="One photograph at a time (G)" data-view="one">
          <Image />
          <span className="max-lg:hidden">One</span>
        </ToggleGroupItem>
        <ToggleGroupItem value="grid" aria-label="All of them, in a grid" title="All of them, in a grid (G)" data-view="grid">
          <Grid3x3 />
          <span className="max-lg:hidden">Grid</span>
        </ToggleGroupItem>
      </ToggleGroup>
    </SectionTools>
  );

  const chips = on.length > 0 && (
    <div className="flex shrink-0 flex-wrap items-center gap-1.5 text-xs" data-slot="filter-chips">
      <span className="text-muted-foreground">
        Showing {total.toLocaleString()} of {summary.photos.toLocaleString()}:
      </span>
      {on.map((one) => (
        <Badge key={one.key} variant="secondary" className="gap-1 pe-1">
          {one.label}
          <button type="button" aria-label={`Turn off: ${one.label}`} onClick={() => onFilters({ ...filters, [one.key]: NO_FILTERS[one.key] })} className="rounded-full p-0.5 outline-none hover:bg-foreground/10 focus-visible:ring-2 focus-visible:ring-ring">
            <X className="size-3" />
          </button>
        </Badge>
      ))}
      <Button variant="ghost" size="xs" onClick={() => onFilters(NO_FILTERS)} data-slot="clear-filters">
        Clear filters
      </Button>
    </div>
  );

  const nothing =
    list.problem && list.total == null ? (
      <Empty data-slot="empty-problem">
        <EmptyHeader>
          <EmptyTitle>The photographs could not be listed</EmptyTitle>
          <EmptyDescription>{list.problem}</EmptyDescription>
        </EmptyHeader>
      </Empty>
    ) : list.total == null ? (
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <Spinner decorative /> Listing the photographs
      </div>
    ) : !summary.photos ? (
      <Empty data-slot="empty-collection">
        <EmptyHeader>
          <EmptyMedia variant="icon">
            <FolderPlus />
          </EmptyMedia>
          <EmptyTitle>No photographs on record yet</EmptyTitle>
          <EmptyDescription>
            Add a folder: every photograph in it is put on record where it is, dated, and its faces found and grouped. Nothing is moved or copied. The same as <code>media photos add FOLDER</code>.
          </EmptyDescription>
        </EmptyHeader>
        <EmptyContent>
          <Button size="sm" onClick={() => page.act({ kind: 'add' })} data-slot="empty-add">
            <FolderPlus />
            Add a folder…
          </Button>
        </EmptyContent>
      </Empty>
    ) : !total ? (
      <Empty data-slot="empty-filtered">
        <EmptyHeader>
          <EmptyMedia variant="icon">
            <ListFilter />
          </EmptyMedia>
          <EmptyTitle>Nothing matches these filters</EmptyTitle>
          <EmptyDescription>{count(summary.photos, 'photograph')} in all. Turn a filter off to see more.</EmptyDescription>
        </EmptyHeader>
        <EmptyContent>
          <Button size="sm" variant="outline" onClick={() => onFilters(NO_FILTERS)}>
            Clear filters
          </Button>
        </EmptyContent>
      </Empty>
    ) : null;

  return (
    <>
      {tools}
      {chips}
      {nothing ? (
        <div className="flex min-h-0 flex-1 items-center justify-center overflow-y-auto rounded-lg border border-dashed">{nothing}</div>
      ) : view === 'one' ? (
        <>
          {row ? (
            <PhotoPane
              id={row.id}
              position={`${(index + 1).toLocaleString()} of ${total.toLocaleString()}`}
              keys={!page.covered}
              onStep={step}
              onDone={(gone) => {
                // Sorted out of a list of what is not sorted, the next one has already taken its place.
                if (!(gone && filters.unsorted)) step(1);
              }}
            />
          ) : (
            <div className="flex min-h-0 flex-1 items-center justify-center rounded-lg bg-black">
              <Spinner decorative className="text-white/70" />
            </div>
          )}
          <PhotoStrip total={total} at={list.at} current={index} onShow={setIndex} />
        </>
      ) : (
        <>
          <div className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground" data-slot="grid-bar">
            <span className="tabular">
              {count(total, 'photograph')}
              {selected.size > 1 ? ` · ${selected.size.toLocaleString()} selected` : ''}
            </span>
            <span className="max-lg:hidden">Click to select, Shift or ⌘/Ctrl-click for more. Double-click or Enter opens one.</span>
            <span className="grow" />
            <Button variant="ghost" size="xs" onClick={() => void selectAll()} data-slot="select-all">
              Select all
            </Button>
            <label className="flex items-center gap-2">
              Size
              <span className="w-28 shrink-0">
                <Slider min={100} max={320} step={10} value={prefs.size} aria-label="Thumbnail size" onValueChange={(value) => setPrefs({ size: Array.isArray(value) ? value[0] : value })} />
              </span>
            </label>
          </div>
          <PhotoGrid total={total} at={list.at} size={prefs.size} current={index} selected={selected} onChoose={(to, how) => void choose(to, how)} onOpen={open} onColumns={setColumns} />
          {selected.size > 0 && (
            <div className="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-2 rounded-lg border bg-card px-3 py-2" data-slot="batch-bar">
              <span className="max-w-64 truncate text-sm font-semibold" data-slot="batch-count">
                {selected.size === 1 && row && selected.has(row.id) ? row.name : `${selected.size.toLocaleString()} selected`}
              </span>
              <Popover open={dating} onOpenChange={setDating}>
                <PopoverTrigger asChild>
                  <Button variant="outline" size="sm" data-slot="batch-date">
                    <CalendarDays />
                    Set the date…
                  </Button>
                </PopoverTrigger>
                <PopoverContent side="top" className="w-80">
                  <DateEditor ids={ids} date={selected.size === 1 ? row?.date : undefined} source={selected.size === 1 ? row?.source : undefined} onDone={() => setDating(false)} />
                </PopoverContent>
              </Popover>
              <Tip text="Gone through: their faces named or set aside, their dates set or let be">
                <Button variant="outline" size="sm" onClick={() => void mark(true)} data-slot="batch-done">
                  <Check />
                  Mark done
                </Button>
              </Tip>
              <Button variant="ghost" size="sm" onClick={() => void mark(false)} data-slot="batch-undone">
                <Undo2 />
                Not done
              </Button>
              <span className="grow" />
              <Button variant="outline" size="sm" onClick={() => page.act({ kind: 'sort', photos: ids })} data-slot="batch-sort">
                <FolderInput />
                Sort into the sorted folder…
              </Button>
              {selected.size > 1 && (
                <Button variant="ghost" size="sm" onClick={() => setSelected(new Set(row ? [row.id] : []))}>
                  Deselect
                </Button>
              )}
            </div>
          )}
        </>
      )}
    </>
  );
}
