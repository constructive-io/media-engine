import { Button } from '@constructive-io/ui/button';
import { DropdownMenu, DropdownMenuContent, DropdownMenuGroup, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from '@constructive-io/ui/dropdown-menu';
import { Spinner } from '@constructive-io/ui/spinner';
import { Tabs, TabsList, TabsTrigger } from '@constructive-io/ui/tabs';
import {
  ArrowLeft,
  CalendarSearch,
  Check,
  ChevronDown,
  CircleAlert,
  CircleCheck,
  Copy,
  FileDown,
  FileUp,
  FolderCog,
  FolderInput,
  FolderOpen,
  FolderOutput,
  FolderPlus,
  History,
  PencilLine,
  ScanFace,
  ScanSearch,
  Star,
  Trash2,
  X,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import { Failed, Frame, Loading } from '../shared/Frame';
import { type KeyGroup, Keys } from '../shared/Keys';
import { ProgressLine } from '../shared/ProgressLine';
import { get, post, said } from '../shared/api';
import { Tip } from '../shared/Tip';
import { dismissToasts, resultToast, say, useUndoKey } from '../shared/toasts';
import { count } from '../shared/words';
import { AlikeSection } from './AlikeSection';
import { ActionCard } from './Cards';
import { FacesSection } from './FacesSection';
import { Library } from './Library';
import { PeopleSection } from './PeopleSection';
import { PhotoPane } from './PhotoPane';
import { SortSection } from './SortSection';
import { Count } from './bits';
import { PhotoStrip } from './lists';
import { type Page, PageContext, type Prefs, type Section, ToolsContext, keepPrefs, keptPrefs, refused, useKeys, usePage } from './state';
import { type Action, type AlikeSet, type Filters, type Job, NO_FILTERS, type Name, type Summary, type Undone } from './types';

const KEYS: KeyGroup[] = [
  {
    title: 'Going through photographs',
    keys: [
      {
        keys: ['←', '→'],
        does: 'The photograph before, the one after',
        each: [
          { keys: ['←'], does: 'The photograph before' },
          { keys: ['→'], does: 'The photograph after' },
        ],
      },
      {
        keys: ['Home', 'End'],
        does: 'The first photograph, the last',
        each: [
          { keys: ['Home'], does: 'The first photograph' },
          { keys: ['End'], does: 'The last photograph' },
        ],
      },
      { keys: ['G'], does: 'The grid, or back to one photograph' },
      { keys: ['Enter'], does: 'Done: gone through' },
      { keys: ['T'], does: 'Say when it was taken' },
      { keys: ['D'], does: 'About the photograph' },
      { keys: ['F'], does: 'Filters' },
      { keys: ['Esc'], does: 'Close what is open', quiet: true },
    ],
  },
  {
    title: 'Faces on a photograph',
    keys: [
      { keys: ['Y'], does: 'Yes, it is who it was offered to be' },
      { keys: ['N'], does: 'No, it is not' },
      { keys: ['M'], does: 'Mark a face it missed' },
      { keys: ['Shift', 'drag'], does: 'The same, at once', quiet: true },
      { keys: ['B'], does: 'Draw the faces, or hide them' },
    ],
  },
  {
    title: 'Suggestions to confirm',
    keys: [
      { keys: ['Y'], does: 'Yes' },
      { keys: ['N'], does: 'No: never offered again' },
      { keys: ['I'], does: 'Not a face' },
      { keys: ['←', '↑', '↓', '→'], does: 'Move', quiet: true },
      { keys: ['Enter'], does: 'See the photograph' },
    ],
  },
  {
    title: 'Look-alikes, and the grid',
    keys: [
      { keys: ['1', '–', '9'], does: 'Choose the copy to keep' },
      { keys: ['Enter'], does: 'Keep it, or open the photograph' },
      { keys: ['K'], does: 'Not the same photograph' },
      { keys: ['Shift', 'arrow'], does: 'Select more, in the grid' },
      { keys: ['⌘ / Ctrl', 'A'], does: 'Select everything shown' },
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

const SECTIONS: Section[] = ['photos', 'faces', 'people', 'sort', 'alike'];
/** What the address said before this page had these parts. */
const OLD: Record<string, [Section, ('groups' | 'suggested')?]> = { groups: ['faces', 'groups'], review: ['faces', 'suggested'], organize: ['photos'] };

/** Photographs shown one at a time over the page: a face's photograph, the copies of a set, a list to sort. */
function Lightbox({ ids, at, onAt, onClose }: { ids: string[]; at: number; onAt(at: number): void; onClose(): void }) {
  const step = (by: number) => onAt(Math.max(0, Math.min(ids.length - 1, at + by)));
  return (
    <div className="fixed inset-0 z-40 flex flex-col gap-2 bg-background px-3 py-2 sm:px-4" data-slot="lightbox" role="region" aria-label="A photograph, over the page">
      <div className="flex shrink-0 items-center gap-3">
        <Tip text="Back" keys="Esc" side="bottom">
          <Button variant="ghost" size="sm" onClick={onClose} data-slot="lightbox-close">
            <ArrowLeft />
            Back
          </Button>
        </Tip>
        <span className="text-sm text-muted-foreground">{ids.length > 1 ? `${count(ids.length, 'photograph')} to go through` : 'One photograph'}</span>
      </div>
      <PhotoPane id={ids[at]} position={ids.length > 1 ? `${at + 1} of ${ids.length}` : 'on its own'} onStep={step} onDone={() => step(1)} onEscape={onClose} />
      {ids.length > 1 && <PhotoStrip total={ids.length} idAt={(index) => ids[index]} current={at} onShow={onAt} />}
    </div>
  );
}

const jobSaid = (job: Job): string => {
  const told = job.result ?? {};
  if (job.error) return job.error;
  if (job.what === 'add') return `${count(told.files ?? 0, 'photograph')}, ${told.new ?? 0} new · ${count(told.faces ?? 0, 'face')} found · ${count(told.groups ?? 0, 'group')} to name${told.failed ? ` · ${told.failed} could not be read` : ''}`;
  if (job.what === 'faces') return `${count(told.faces ?? 0, 'face')} in ${count(told.photos ?? 0, 'photograph')} · ${count(told.groups ?? 0, 'group')} to name${told.failed ? ` · ${told.failed} could not be read` : ''}`;
  return `${count(told.pairs ?? 0, 'pair')} look alike, ${told.sure ?? 0} surely`;
};

/** How far something long is, at the foot of the window while it goes on, and what came of it after. */
function JobHud({ job, onClose }: { job: Job; onClose(): void }) {
  // A folder is said by its own name and the one it is in: the whole path is long, and is in the tooltip.
  const title = job.title.replace(/^(\S+ )(\/.*|~\/.*)$/, (_, verb: string, path: string) => `${verb}${path.replace(/\/+$/, '').split('/').slice(-2).join('/')}`);
  return (
    <div role="status" data-slot="job" data-running={job.running ? '' : undefined} className="fixed right-4 bottom-4 z-50 flex w-88 max-w-[calc(100vw-2rem)] items-start gap-3 rounded-lg border bg-popover px-4 py-3 text-popover-foreground shadow-lg">
      {job.running ? <Spinner decorative className="mt-0.5 shrink-0" /> : job.error ? <CircleAlert className="mt-0.5 size-4 shrink-0 text-destructive" /> : <CircleCheck className="mt-0.5 size-4 shrink-0 text-success" />}
      <div className="min-w-0 flex-1">
        <div className="truncate text-sm font-medium" title={job.title}>
          {job.running ? title : job.error ? `${title}: stopped` : `${title}: done`}
        </div>
        <div className="tabular text-xs break-words text-muted-foreground" data-slot="job-said">
          {job.running ? (job.lines[job.lines.length - 1] ?? 'Starting…') : jobSaid(job)}
        </div>
      </div>
      {!job.running && (
        <Button variant="ghost" size="icon-xs" className="-me-1.5 -mt-1 shrink-0" aria-label="Close this message" onClick={onClose}>
          <X />
        </Button>
      )}
    </div>
  );
}

/** Everything that touches files, or the whole collection, in one place in the header. */
function FilesMenu() {
  const page = usePage();
  const { summary, prefs } = page;
  const busy = !!page.job?.running;
  const keepSure = async () => {
    try {
      const sets = await get<AlikeSet[]>('/api/alike', { sure: 1 });
      page.act({ kind: 'keep-sure', sets: sets.filter((set) => set.sure && !set.differ) });
    } catch (error) {
      refused(error);
    }
  };
  const readDates = async () => {
    try {
      const told = await post<{ read: number; undated: number }>('/api/dates/read', {});
      say.success({ message: `${count(told.read, 'date')} read again`, description: `${told.undated.toLocaleString()} undated. A date a person gave is kept.` });
      await page.refresh();
    } catch (error) {
      refused(error);
    }
  };
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="sm" data-slot="files-menu" aria-label="Sort and move">
          <FolderOutput />
          <span className="max-lg:hidden">Sort &amp; move</span>
          <ChevronDown className="opacity-60" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-88 max-w-[calc(100vw-1rem)]" data-slot="files-menu-content">
        <DropdownMenuGroup>
          <DropdownMenuLabel>Sort, into one folder</DropdownMenuLabel>
          <DropdownMenuItem onClick={() => page.act({ kind: 'ready' })} data-slot="files-ready">
            <Check />
            Mark every ready photograph done…
            <Count>{summary.sorting.ready.toLocaleString()} ready</Count>
          </DropdownMenuItem>
          <DropdownMenuItem onClick={() => page.act({ kind: 'sort', photos: null })} data-slot="files-sort">
            <FolderInput />
            Sort everything done…
            <Count>{summary.sorting.done.toLocaleString()} done</Count>
          </DropdownMenuItem>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuGroup>
          <DropdownMenuLabel>Organize everything, by a pattern</DropdownMenuLabel>
          <DropdownMenuItem onClick={() => page.act({ kind: 'organize', rename: false })} data-slot="files-copy">
            <Copy />
            Copy into a folder…
          </DropdownMenuItem>
          <DropdownMenuItem onClick={() => page.act({ kind: 'organize', rename: true })} data-slot="files-rename">
            <PencilLine />
            Rename where they are…
          </DropdownMenuItem>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuGroup>
          <DropdownMenuLabel>Look-alikes</DropdownMenuLabel>
          <DropdownMenuItem disabled={busy} onClick={() => void page.start({ what: 'alike' })} data-slot="files-find">
            <ScanSearch />
            Look for look-alikes
          </DropdownMenuItem>
          <DropdownMenuItem onClick={() => void keepSure()} data-slot="files-keep-sure">
            <Star />
            Keep the best of every sure set…
          </DropdownMenuItem>
          <DropdownMenuItem onClick={() => page.act({ kind: 'empty' })} data-slot="files-empty">
            <Trash2 />
            Empty the duplicates folder…
          </DropdownMenuItem>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuGroup>
          <DropdownMenuLabel>The collection</DropdownMenuLabel>
          <DropdownMenuItem disabled={busy} onClick={() => page.act({ kind: 'add' })} data-slot="files-add">
            <FolderPlus />
            Add a folder of photographs…
          </DropdownMenuItem>
          <DropdownMenuItem disabled={busy || !summary.unlooked} onClick={() => void page.start({ what: 'faces' })} data-slot="files-faces">
            <ScanFace />
            Look for faces
            <Count>{summary.unlooked ? `${summary.unlooked.toLocaleString()} not looked at` : 'all looked at'}</Count>
          </DropdownMenuItem>
          <DropdownMenuItem onClick={() => void readDates()} data-slot="files-dates">
            <CalendarSearch />
            Read every date again
          </DropdownMenuItem>
          <DropdownMenuItem onClick={() => page.act({ kind: 'export' })} data-slot="files-export">
            <FileDown />
            Export names and dates…
          </DropdownMenuItem>
          <DropdownMenuItem onClick={() => page.act({ kind: 'import' })} data-slot="files-import">
            <FileUp />
            Import names and dates…
          </DropdownMenuItem>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuItem onClick={() => page.act({ kind: 'history' })} data-slot="files-history">
          <History />
          History and undo…
        </DropdownMenuItem>
        <DropdownMenuItem onClick={() => page.act({ kind: 'folders' })} data-slot="files-folders">
          <FolderCog />
          Folders and sorting…
        </DropdownMenuItem>
        <DropdownMenuItem disabled={!prefs.into.trim()} onClick={() => page.reveal({ path: prefs.into.trim() })} data-slot="files-reveal">
          <FolderOpen />
          Show the sorted folder in {summary.manager}
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        <div className="flex items-start gap-2 px-2 py-1.5 text-xs text-muted-foreground" data-slot="no-delete">
          <Trash2 className="mt-0.5 size-3.5 shrink-0" />
          <span>Nothing is ever deleted here. Files are moved, never written over, and every batch can be put back from History.</span>
        </div>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

export function App() {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [names, setNames] = useState<Name[]>([]);
  const [problem, setProblem] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const [prefs, setPrefsTo] = useState<Prefs>(keptPrefs);
  const [section, setSection] = useState<Section>('photos');
  const [part, setPart] = useState<'groups' | 'suggested'>('groups');
  const [filters, setFilters] = useState<Filters>(NO_FILTERS);
  const [action, setAction] = useState<Action | null>(null);
  const [looking, setLooking] = useState<{ ids: string[]; at: number } | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [jobShown, setJobShown] = useState(true);
  const [keys, setKeys] = useState(false);
  const [tools, setTools] = useState<HTMLElement | null>(null);

  const first = useRef(true);
  const refresh = useCallback(async () => {
    try {
      const [told, people] = await Promise.all([get<Summary>('/api/summary'), get<Name[]>('/api/names')]);
      setSummary(told);
      setNames(people);
      // What ended before this page was opened is not news to it.
      if (first.current && told.job && !told.job.running) setJobShown(false);
      first.current = false;
      setJob((was) => told.job ?? was);
      setProblem(null);
      setVersion((n) => n + 1);
    } catch (error) {
      setProblem(said(error));
    }
  }, []);

  // Where the page starts: what the address says, as `#sort`, or `#photo/ID` for one photograph over the rest.
  useEffect(() => {
    const [first, id] = location.hash.slice(1).split('/');
    if (first === 'photo' && id) setLooking({ ids: [id], at: 0 });
    else if (SECTIONS.includes(first as Section)) setSection(first as Section);
    else if (OLD[first]) {
      setSection(OLD[first][0]);
      if (OLD[first][1]) setPart(OLD[first][1]!);
    }
    void refresh();
  }, [refresh]);

  const go = useCallback((to: Section, narrow?: Partial<Filters>, toPart?: 'groups' | 'suggested') => {
    setSection(to);
    if (narrow) setFilters({ ...NO_FILTERS, ...narrow });
    if (toPart) setPart(toPart);
    setLooking(null);
    history.replaceState(null, '', `#${to}`);
  }, []);

  const setPrefs = useCallback((change: Partial<Prefs>) => {
    setPrefsTo((was) => {
      const next = { ...was, ...change };
      keepPrefs(next);
      return next;
    });
  }, []);

  // Something long is going on: how far it is, asked for until it ends, and then what there is now.
  const running = !!job?.running;
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(async () => {
      try {
        const told = await get<{ job: Job | null }>('/api/job');
        if (told.job) setJob(told.job);
        if (!told.job?.running) void refresh();
      } catch {
        /* asked again in a moment */
      }
    }, 700);
    return () => window.clearInterval(timer);
  }, [running, refresh]);

  // What came of it stays a while, then goes; what went wrong stays until it is closed.
  const over = !!job && !job.running && !job.error;
  useEffect(() => {
    if (!over || !jobShown) return;
    const timer = window.setTimeout(() => setJobShown(false), 9000);
    return () => window.clearTimeout(timer);
  }, [over, jobShown, job?.id]);

  useUndoKey();
  const manager = summary?.manager ?? 'the file manager';
  const page: Page | null = useMemo(() => {
    if (!summary) return null;
    const undo = async (batch?: string) => {
      try {
        const told = await post<Undone>('/api/organize/undo', batch ? { batch } : {});
        await refresh();
        if (told.failed.length) say.warning({ message: `Put back ${count(told.undone, 'file')}; ${told.failed.length} could not be`, description: told.failed[0][1] });
        else say.success({ message: `Undone: ${count(told.undone, 'file')} put back where ${told.undone === 1 ? 'it was' : 'they were'}` });
      } catch (error) {
        refused(error);
      }
    };
    return {
      summary,
      names,
      version,
      refresh,
      prefs,
      setPrefs,
      act: (next) => {
        dismissToasts(); // what an earlier one said is not left over the card
        setAction(next);
      },
      look: (ids, at) => ids.length && setLooking({ ids, at }),
      reveal: (what) => void post('/api/reveal', what).catch(refused),
      copyPath: async (path) => {
        try {
          await navigator.clipboard.writeText(path);
          say.success({ message: 'Path copied', description: path });
        } catch (error) {
          refused(error);
        }
      },
      go,
      undo,
      job,
      covered: !!looking,
      start: async (body) => {
        try {
          const told = await post<{ job: Job }>('/api/job/start', body);
          setJob(told.job);
          setJobShown(true);
          if (!told.job.running) void refresh();
        } catch (error) {
          refused(error);
        }
      },
    };
  }, [summary, names, version, refresh, prefs, setPrefs, go, job, looking]);

  const pageNow = useRef(page);
  pageNow.current = page;
  useKeys((key, event) => {
    if (event.metaKey || event.ctrlKey || key !== '?') return;
    setKeys(true);
    return true;
  });

  if (!summary || !page)
    return (
      <Frame title="Photographs" serves="media photos serve">
        {problem ? <Failed title="The collection could not be read">{problem}</Failed> : <Loading>Reading the collection</Loading>}
      </Frame>
    );

  const sorting = summary.sorting;
  const toName = summary.groups + summary.suggested;
  const progress = summary.photos > 0 && (
    <ProgressLine
      value={sorting.sorted}
      max={sorting.photos}
      label="How much of the collection is sorted"
      said={
        <Tip text="How far the collection is: what is sorted, done and still in the way" side="bottom">
          <button type="button" className="underline-offset-2 rounded-sm outline-none hover:underline focus-visible:underline focus-visible:ring-2 focus-visible:ring-ring max-md:hidden" data-slot="progress-go" onClick={() => go('sort')}>
            {sorting.sorted.toLocaleString()} of {summary.photos.toLocaleString()} sorted
          </button>
        </Tip>
      }
    />
  );

  const tab = (value: Section, label: string, n?: number) => (
    <TabsTrigger value={value} data-section={value} className="min-h-8 gap-1.5">
      {label}
      {n ? <span className="tabular text-xs text-muted-foreground">{n.toLocaleString()}</span> : null}
    </TabsTrigger>
  );
  const tabs = (
    <Tabs value={section} onValueChange={(value) => go(value as Section)}>
      <TabsList aria-label="The parts of the page">
        {tab('photos', 'Photos')}
        {tab('faces', 'Faces', toName)}
        {tab('people', 'People')}
        {tab('sort', 'Sort', sorting.ready + sorting.done)}
        {tab('alike', 'Look-alikes', summary.alikeSets)}
      </TabsList>
    </Tabs>
  );
  const actions = (
    <>
      <div ref={setTools} className="flex items-center gap-1.5" data-slot="section-tools" />
      <FilesMenu />
    </>
  );

  // Everything the page can do, for ⌘K: its keys, its parts, and the work it can start.
  const commands: KeyGroup[] = [
    {
      title: 'Go to',
      keys: [
        { keys: [], does: 'Photographs', run: () => go('photos') },
        { keys: [], does: 'Photographs not sorted yet', run: () => go('photos', { unsorted: true }) },
        { keys: [], does: `Faces to name${toName ? ` (${toName.toLocaleString()})` : ''}`, run: () => go('faces') },
        { keys: [], does: 'People', run: () => go('people') },
        { keys: [], does: 'Sort into folders', run: () => go('sort') },
        { keys: [], does: 'Look-alikes', run: () => go('alike') },
      ],
    },
    ...KEYS,
    {
      title: 'The collection',
      keys: [{ keys: [], does: 'Look for faces in what has not been looked at', run: () => void page.start({ what: 'faces' }) }],
    },
  ];

  return (
    <PageContext.Provider value={page}>
      <ToolsContext.Provider value={tools}>
        <Frame
          title="Photographs"
          hint={`${count(summary.photos, 'photograph')} · ${count(summary.faces, 'face')}, ${summary.named.toLocaleString()} named`}
          progress={progress}
          tabs={tabs}
          actions={actions}
          onKeys={() => setKeys(true)}
          commands={commands}
          serves="media photos serve"
        >
          {summary.unlooked > 0 && summary.photos > 0 && (
            <div role="status" className="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border border-info/40 bg-info/10 px-3 py-1.5 text-sm" data-slot="unlooked">
              <ScanFace className="size-4 shrink-0 text-info" />
              <span className="min-w-0 flex-1">
                {count(summary.unlooked, 'photograph')} {summary.unlooked === 1 ? 'has' : 'have'} not been looked at for faces
                <span className="text-muted-foreground max-sm:hidden"> · until then, nobody in {summary.unlooked === 1 ? 'it' : 'them'} can be named or suggested</span>
              </span>
              <Button size="xs" variant="outline" disabled={running} onClick={() => void page.start({ what: 'faces' })} data-slot="unlooked-look">
                {running && job?.what === 'faces' ? 'Looking…' : 'Look for faces'}
              </Button>
            </div>
          )}
          {section === 'photos' && <Library filters={filters} onFilters={setFilters} />}
          {section === 'faces' && <FacesSection part={part} onPart={setPart} />}
          {section === 'people' && <PeopleSection />}
          {section === 'sort' && <SortSection />}
          {section === 'alike' && <AlikeSection />}

          {looking && <Lightbox ids={looking.ids} at={looking.at} onAt={(at) => setLooking((was) => (was ? { ...was, at } : was))} onClose={() => setLooking(null)} />}
          {job && jobShown && <JobHud job={job} onClose={() => setJobShown(false)} />}
          <Keys open={keys} onOpenChange={setKeys} groups={KEYS} />
          {action && (
            <ActionCard
              action={action}
              onClose={() => setAction(null)}
              onDone={(done) => {
                setAction(null);
                void refresh();
                resultToast({
                  message: done.message,
                  description: done.description,
                  problems: done.problems,
                  manager,
                  reveal: done.reveal ? () => pageNow.current?.reveal(done.reveal!) : undefined,
                  undo: done.undo ? () => void pageNow.current?.undo(done.undo!) : undefined,
                });
              }}
            />
          )}
        </Frame>
      </ToolsContext.Provider>
    </PageContext.Provider>
  );
}
