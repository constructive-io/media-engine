import { Alert, AlertDescription, AlertTitle } from '@constructive-io/ui/alert';
import { Button } from '@constructive-io/ui/button';
import { Checkbox } from '@constructive-io/ui/checkbox';
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogPanel, DialogPopup, DialogTitle } from '@constructive-io/ui/dialog';
import { Input } from '@constructive-io/ui/input';
import { Label } from '@constructive-io/ui/label';
import { Radio, RadioGroup } from '@constructive-io/ui/radio-group';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@constructive-io/ui/select';
import { Spinner } from '@constructive-io/ui/spinner';
import { ArrowRight, Ban, FolderSearch, TriangleAlert, Undo2 } from 'lucide-react';
import { type ReactNode, useEffect, useId, useRef, useState } from 'react';

import { post, said } from '../shared/api';
import { cn } from '../shared/cn';
import { type Action, type FileRow, type Listing, type Moved, type Shared, type Swept, type Where, count, rated } from './types';

/** What a card is given to do its work, and to say what it did. */
export type Doing = {
  listing: Listing;
  /** Called when files were copied or moved: the page lists the folder again and says what happened. */
  onDone(done: { message: string; description?: string; problems?: string[]; reveal?: object; undo?: string | null; moved: boolean }): void;
  onClose(): void;
};

const LAST = 'media-view:last-folder';
const remembered = (purpose: string): string => {
  try {
    return localStorage.getItem(`${LAST}:${purpose}`) ?? '';
  } catch {
    return '';
  }
};
const remember = (purpose: string, path: string): void => {
  try {
    localStorage.setItem(`${LAST}:${purpose}`, path);
  } catch {
    /* nowhere to keep it: it is typed again next time */
  }
};

/** Ask the engine what would happen, a moment after the last change to what is asked. */
function usePreview<T>(ask: (() => Promise<T>) | null, key: string): { told: T | null; problem: string | null; busy: boolean } {
  const [state, setState] = useState<{ told: T | null; problem: string | null; busy: boolean; key: string }>({ told: null, problem: null, busy: false, key: '' });
  const asking = useRef(ask);
  asking.current = ask;
  useEffect(() => {
    if (!asking.current) return setState({ told: null, problem: null, busy: false, key });
    let stale = false;
    setState((was) => ({ ...was, busy: true }));
    const timer = window.setTimeout(async () => {
      try {
        const told = await asking.current!();
        if (!stale) setState({ told, problem: null, busy: false, key });
      } catch (error) {
        if (!stale) setState({ told: null, problem: said(error), busy: false, key });
      }
    }, 200);
    return () => {
      stale = true;
      window.clearTimeout(timer);
    };
  }, [key]);
  return state.key === key || state.busy ? state : { told: null, problem: null, busy: false };
}

/**
 * Where files go: a path typed in, or a folder chosen in the machine's own dialog where the engine can open
 * one. What is at the path is said under it as it is typed.
 */
function FolderField({ purpose, value, onChange, listing, onWhere }: { purpose: 'share' | 'move'; value: string; onChange(value: string): void; listing: Listing; onWhere(where: Where | null): void }) {
  const id = useId();
  const [choosing, setChoosing] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const typed = value.trim();
  const { told: where, busy } = usePreview<Where>(typed ? () => post<Where>('/api/where', { to: typed, for: purpose }) : null, `${purpose}:${typed}`);
  useEffect(() => onWhere(where), [where, onWhere]);

  const choose = async () => {
    setChoosing(true);
    setProblem(null);
    try {
      const told = await post<{ path: string | null; unavailable: boolean }>('/api/choose-folder', { for: purpose });
      if (told.path) onChange(told.path);
      else if (told.unavailable) setProblem('This machine has no folder dialog the page can open. Type the folder’s path instead.');
    } catch (error) {
      setProblem(said(error));
    } finally {
      setChoosing(false);
    }
  };

  return (
    <div className="flex flex-col gap-1.5" data-slot="folder-field">
      <Label htmlFor={id}>{purpose === 'move' ? 'Move them to this folder' : 'Copy them to this folder'}</Label>
      <div className="flex gap-2">
        <Input
          id={id}
          className="min-w-0 flex-1 font-mono text-xs"
          placeholder="~/Desktop/Handover"
          autoComplete="off"
          spellCheck={false}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          data-slot="folder-path"
        />
        {listing.chooser && (
          <Button variant="outline" onClick={() => void choose()} disabled={choosing} data-slot="choose-folder">
            {choosing ? <Spinner decorative /> : <FolderSearch />}
            Choose…
          </Button>
        )}
      </div>
      <p className={cn('min-h-4 text-xs break-words', where?.refused || problem ? 'text-destructive' : 'text-muted-foreground')} data-slot="folder-said" aria-live="polite">
        {choosing
          ? 'A folder dialog is open on this machine. It may be behind this window.'
          : problem
            ? problem
            : !typed
              ? `Type the folder’s whole path, starting at / or ~${listing.chooser ? ', or choose it.' : '.'} A folder that is not there yet is made.`
              : busy && !where
                ? 'Looking…'
                : where?.refused
                  ? where.refused
                  : where?.exists
                    ? `${where.path} is there${where.holds ? `, with ${count(where.holds, 'thing')} in it` : ', and empty'}.`
                    : where
                      ? `${where.path} is not there yet: it will be made.`
                      : ''}
      </p>
    </div>
  );
}

/** The files a card is about, in a list that scrolls: each by name, and where it goes when that is said. */
function FileList({ title, rows, empty }: { title: string; rows: { name: string; to?: string }[]; empty?: string }) {
  const SHOWN = 400;
  return (
    <div className="flex flex-col gap-1.5" data-slot="file-list">
      <div className="text-xs font-medium text-muted-foreground">{title}</div>
      {rows.length ? (
        <ul className="max-h-40 overflow-y-auto rounded-md border bg-muted/30 px-3 py-2 font-mono text-xs leading-5" tabIndex={0}>
          {rows.slice(0, SHOWN).map((row) => (
            <li key={row.name + (row.to ?? '')} className="flex items-baseline gap-2">
              <span className={cn('min-w-0 truncate', row.to && 'max-w-[45%] shrink-0')}>{row.name}</span>
              {row.to && (
                <>
                  <ArrowRight className="size-3 shrink-0 self-center text-muted-foreground" />
                  {/* cut at its start when it is long: the end of a path is the part that says where */}
                  <span className="min-w-0 flex-1 truncate text-left text-muted-foreground [direction:rtl]" title={row.to}>
                    <bdi>{row.to}</bdi>
                  </span>
                </>
              )}
            </li>
          ))}
          {rows.length > SHOWN && <li className="text-muted-foreground">and {(rows.length - SHOWN).toLocaleString()} more</li>}
        </ul>
      ) : (
        <p className="rounded-md border border-dashed px-3 py-2 text-xs text-muted-foreground">{empty ?? 'None.'}</p>
      )}
    </div>
  );
}

/** What will not happen, and how to undo what will. */
function Assurances({ wont, undo }: { wont: string[]; undo: string }) {
  return (
    <div className="flex flex-col gap-1.5 text-sm" data-slot="assurances">
      {wont.map((line) => (
        <div key={line} className="flex items-start gap-2">
          <Ban className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" />
          <span>{line}</span>
        </div>
      ))}
      <div className="flex items-start gap-2">
        <Undo2 className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" />
        <span>{undo}</span>
      </div>
    </div>
  );
}

function Left({ left }: { left: string[] }) {
  if (!left.length) return null;
  return (
    <Alert variant="warning" data-slot="left">
      <TriangleAlert />
      <AlertTitle>{count(left.length, 'file')} will stay where {left.length === 1 ? 'it is' : 'they are'}</AlertTitle>
      <AlertDescription>
        <ul className="max-h-24 overflow-y-auto text-xs">
          {left.map((line) => (
            <li key={line} className="break-words">
              {line}
            </li>
          ))}
        </ul>
      </AlertDescription>
    </Alert>
  );
}

function FromTo({ from, to, fromLabel = 'From', toLabel = 'To' }: { from: string; to: string | null; fromLabel?: string; toLabel?: string }) {
  return (
    <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1 text-xs" data-slot="from-to">
      <dt className="text-muted-foreground">{fromLabel}</dt>
      <dd className="font-mono break-all">{from}</dd>
      <dt className="text-muted-foreground">{toLabel}</dt>
      <dd className="font-mono break-all">{to ?? <span className="font-sans text-muted-foreground">not chosen yet</span>}</dd>
    </dl>
  );
}

/** The frame every card has: what it is, the plan, and a button that names what it does. */
function Card({
  title,
  sentence,
  moves,
  children,
  confirm,
  disabled,
  busy,
  problem,
  onConfirm,
  onClose,
}: {
  title: string;
  sentence: ReactNode;
  /** A move is said and coloured as the thing that changes the disk; a copy is not. */
  moves: boolean;
  children: ReactNode;
  confirm: string;
  disabled: boolean;
  busy: boolean;
  problem: string | null;
  onConfirm(): Promise<void>;
  onClose(): void;
}) {
  const [doing, setDoing] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const go = async () => {
    setDoing(true);
    setFailed(null);
    try {
      await onConfirm();
    } catch (error) {
      setFailed(said(error));
    } finally {
      setDoing(false);
    }
  };
  return (
    <Dialog open onOpenChange={(open) => !open && !doing && onClose()}>
      <DialogPopup className="sm:max-w-xl" data-slot="action-card">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription data-slot="sentence">{sentence}</DialogDescription>
        </DialogHeader>
        <DialogPanel className="flex flex-col gap-4">
          {children}
          {(problem || failed) && (
            <Alert variant="destructive" data-slot="refused">
              <TriangleAlert />
              <AlertTitle>{failed ? 'That was not done' : 'That cannot be done as asked'}</AlertTitle>
              <AlertDescription>{failed ?? problem}</AlertDescription>
            </Alert>
          )}
        </DialogPanel>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={doing}>
            Cancel
          </Button>
          <Button variant={moves ? 'destructive' : 'default'} onClick={() => void go()} disabled={disabled || doing || busy} data-slot="confirm">
            {(doing || busy) && <Spinner decorative />}
            {confirm}
          </Button>
        </DialogFooter>
      </DialogPopup>
    </Dialog>
  );
}

const numbers = (files: FileRow[]): number[] => files.map((file) => file.i);

function CopyCard({ action, listing, onDone, onClose, all }: Doing & { action: Extract<Action, { kind: 'copy' }>; all: FileRow[] }) {
  const [what, setWhat] = useState(action.what);
  const [stars, setStars] = useState('4');
  const [tag, setTag] = useState('');
  const [to, setTo] = useState(() => remembered('share'));
  const [prune, setPrune] = useState(false);
  const [where, setWhere] = useState<Where | null>(null);
  const ready = !!where?.path && !where.refused && where.path !== null && to.trim() !== '';
  const asked = { to: to.trim(), what, stars: Number(stars), tag: tag.trim() || undefined, files: what === 'selection' ? numbers(action.files) : undefined, prune };
  const { told, problem, busy } = usePreview<Shared>(ready ? () => post<Shared>('/api/share', { ...asked, dry: true }) : null, ready ? JSON.stringify(asked) : '');

  // Before a folder is named, what would go is worked out here, from what the page knows of each file.
  const word = tag.trim().toLowerCase();
  const here = all.filter((file) => !file.floor);
  const candidates = (what === 'selection' ? action.files.filter((file) => !file.floor) : here)
    .filter((file) => file.flag !== 'reject')
    .filter((file) => what === 'selection' || file.flag === 'pick' || (what === 'stars' && (file.stars || 0) >= Number(stars)))
    .filter((file) => !word || (file.tags || []).some((one) => one.toLowerCase() === word));
  const going = told ? told.copied : candidates.map((file) => file.name);
  const pruning = told ? told.pruned.length : 0;
  const unrated = here.filter((file) => !rated(file)).length;

  const confirm = async () => {
    const done = await post<Shared>('/api/share', asked);
    remember('share', asked.to);
    const parts = [done.same ? `${count(done.same, 'file')} already there` : '', done.pruned.length ? `${count(done.pruned.length, 'earlier copy', 'earlier copies')} removed` : ''].filter(Boolean);
    onDone({
      message: `Copied ${count(done.copied.length, 'file')}, without notes`,
      description: [done.to, ...parts].join(' · '),
      problems: done.left,
      reveal: { path: done.to },
      moved: false,
    });
  };

  return (
    <Card
      title="Copy to a folder"
      sentence={
        <>
          {count(going.length, 'file')} will be copied{where?.path && ready ? <> into <span className="font-mono text-xs break-all">{where.path}</span></> : ' into the folder you name'}, under the same names. The copies are
          for handing to somebody: nothing you said about a file goes with it.
        </>
      }
      moves={false}
      confirm={!ready ? 'Name a folder first' : going.length || pruning ? `Copy ${count(going.length, 'file')}${pruning ? ` and remove ${pruning}` : ''}` : 'Nothing new to copy'}
      disabled={!ready || !told || !(going.length || pruning)}
      busy={busy}
      problem={problem}
      onConfirm={confirm}
      onClose={onClose}
    >
      <div className="flex flex-col gap-2">
        <Label>What to copy</Label>
        <RadioGroup value={what} onValueChange={(value) => setWhat(value as typeof what)} className="gap-2" data-slot="copy-what">
          <label className="flex items-center gap-2 text-sm">
            <Radio value="picks" /> The picks
          </label>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <label className="flex items-center gap-2">
              <Radio value="stars" /> The picks, and everything with
            </label>
            <Select value={stars} onValueChange={(value) => { setStars(value as string); setWhat('stars'); }}>
              <SelectTrigger size="sm" className="w-40" aria-label="How many stars">
                <SelectValue>{(value: string) => (value === '5' ? '5 stars' : `${value} star${value === '1' ? '' : 's'} or more`)}</SelectValue>
              </SelectTrigger>
              <SelectContent>
                {['1', '2', '3', '4', '5'].map((n) => (
                  <SelectItem key={n} value={n}>
                    {n === '5' ? '5 stars' : `${n} star${n === '1' ? '' : 's'} or more`}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <label className={cn('flex items-center gap-2 text-sm', !action.files.length && 'text-muted-foreground')}>
            <Radio value="selection" disabled={!action.files.length} /> {action.files.length ? `The ${count(action.files.length, 'file')} selected` : 'The selected files (none are selected)'}
          </label>
        </RadioGroup>
        <div className="flex items-center gap-2">
          <Label htmlFor="copy-tag" className="shrink-0 text-xs font-normal text-muted-foreground">
            Only those tagged
          </Label>
          <Input id="copy-tag" size="sm" className="w-44" placeholder="any tag" value={tag} onChange={(event) => setTag(event.target.value)} />
        </div>
      </div>
      <FolderField purpose="share" value={to} onChange={setTo} listing={listing} onWhere={setWhere} />
      <FromTo from={listing.folder} to={ready ? where!.path : null} />
      <FileList
        title={told ? `To be copied (${going.length.toLocaleString()})${told.same ? ` · ${count(told.same, 'file')} already there and unchanged` : ''}` : `Chosen (${going.length.toLocaleString()})`}
        rows={going.map((name) => ({ name }))}
        empty={told?.same ? 'Everything chosen is there already, unchanged.' : 'Nothing is chosen: pick files (P) or give them stars first.'}
      />
      {told && (told.stale.length > 0 || told.pruned.length > 0) && (
        <label className="flex items-start gap-2 text-sm" data-slot="prune">
          <Checkbox checked={prune} onCheckedChange={(checked) => setPrune(checked === true)} className="mt-0.5" />
          <span>
            {count(told.stale.length + told.pruned.length, 'file')} copied there before {told.stale.length + told.pruned.length === 1 ? 'is' : 'are'} no longer chosen. Remove {told.stale.length + told.pruned.length === 1 ? 'that copy' : 'those copies'} from the
            other folder too.
            <span className="block text-xs text-muted-foreground">Only copies this made, unchanged since. The originals stay here.</span>
          </span>
        </label>
      )}
      {told && <Left left={told.left} />}
      {what !== 'selection' && unrated > 0 && <p className="text-xs text-muted-foreground">{count(unrated, 'file')} here {unrated === 1 ? 'has' : 'have'} no rating yet, and {unrated === 1 ? 'is' : 'are'} not copied.</p>}
      <Assurances
        wont={['Notes, ratings, tags and comments are not copied.', 'Nothing is moved or removed here: the originals stay.', 'A file already in that folder that this did not put there is never written over.']}
        undo={`To undo, remove the copies in ${listing.manager}: they are ordinary files.`}
      />
    </Card>
  );
}

function MoveCard({ action, listing, onDone, onClose }: Doing & { action: Extract<Action, { kind: 'move' }> }) {
  const [to, setTo] = useState(() => remembered('move'));
  const [where, setWhere] = useState<Where | null>(null);
  const ready = !!where?.path && !where.refused && to.trim() !== '';
  const files = numbers(action.files);
  const { told, problem, busy } = usePreview<Moved>(ready ? () => post<Moved>('/api/move', { to: to.trim(), files, dry: true }) : null, ready ? `${to.trim()}:${files.join(',')}` : '');
  const going = told ? told.moved : action.files.map((file) => ({ name: file.name, to: undefined }));
  const confirm = async () => {
    const done = await post<Moved>('/api/move', { to: to.trim(), files });
    remember('move', to.trim());
    onDone({ message: `Moved ${count(done.moved.length, 'file')}, with ${done.moved.length === 1 ? 'its' : 'their'} notes`, description: done.to, problems: done.left, reveal: { path: done.to }, undo: done.undo, moved: true });
  };
  return (
    <Card
      title="Move to a folder"
      sentence={
        <>
          {count(going.length, 'file')} will leave this folder{ready ? <> for <span className="font-mono text-xs break-all">{where!.path}</span></> : ' for the folder you name'}, each with its notes file, so its stars, tags and comments stay with it.
        </>
      }
      moves
      confirm={!ready ? 'Name a folder first' : going.length ? `Move ${count(going.length, 'file')}` : 'Nothing can move'}
      disabled={!ready || !told || !going.length}
      busy={busy}
      problem={problem}
      onConfirm={confirm}
      onClose={onClose}
    >
      <Alert variant="warning">
        <TriangleAlert />
        <AlertTitle>This moves files on your disk</AlertTitle>
        <AlertDescription>They leave this folder. It can be undone from the message that follows.</AlertDescription>
      </Alert>
      <FolderField purpose="move" value={to} onChange={setTo} listing={listing} onWhere={setWhere} />
      <FromTo from={listing.folder} to={ready ? where!.path : null} />
      <FileList title={`To be moved (${going.length.toLocaleString()})`} rows={going} empty="None of them can move there." />
      {told?.left.some((line) => line.includes('has the same name')) && (
        <p className="text-sm text-warning" data-slot="same-name">
          Some of the files chosen have the same name. They all go straight into the one folder, so of each such name only the first goes; the others stay here, as listed below.
        </p>
      )}
      {told && <Left left={told.left} />}
      <Assurances
        wont={['Nothing is deleted.', 'Nothing is written over: a file whose name is taken there stays here.', 'A file and its notes are never parted: both move, or neither.']}
        undo="To undo, use Undo in the message that follows, or move them back the same way."
      />
    </Card>
  );
}

const BELOW = [
  ['', 'Only what is rejected'],
  ['2', 'Rejected, and 1 star'],
  ['3', 'Rejected, and under 3 stars'],
  ['4', 'Rejected, and under 4 stars'],
  ['5', 'Rejected, and under 5 stars'],
];

function FloorCard({ action, listing, onDone, onClose }: Doing & { action: Extract<Action, { kind: 'floor' }> }) {
  const [below, setBelow] = useState('');
  const only = action.files ? numbers(action.files) : null;
  const asked = only ? { only, reject: true } : { below: below ? Number(below) : null, way: 'out' };
  const { told, problem, busy } = usePreview<Swept>(() => post<Swept>('/api/sweep', { ...asked, dry: true }), JSON.stringify(asked));
  const toReject = action.files ? action.files.filter((file) => file.flag !== 'reject').length : 0;
  const confirm = async () => {
    const done = await post<Swept>('/api/sweep', asked);
    onDone({
      message: `Moved ${count(done.out, 'file')} to the cutting room floor`,
      description: done.floor,
      problems: [...done.left, ...done.notes],
      reveal: { what: 'floor' },
      undo: done.undo,
      moved: true,
    });
  };
  const out = told?.out ?? 0;
  return (
    <Card
      title="Move to the cutting room floor"
      sentence={
        <>
          {only
            ? `${count(only.length, 'file')} will be ${toReject ? 'marked Reject and ' : ''}moved out of this folder to the cutting room floor.`
            : `${count(out, 'rejected file')} will be moved out of this folder to the cutting room floor.`}{' '}
          The floor is the bin here: a folder beside this one, where nothing is ever deleted.
        </>
      }
      moves
      confirm={out ? `Move ${count(out, 'file')} to the floor` : 'Nothing to move'}
      disabled={!told || !out}
      busy={busy}
      problem={problem}
      onConfirm={confirm}
      onClose={onClose}
    >
      <Alert variant="warning">
        <TriangleAlert />
        <AlertTitle>This moves files on your disk</AlertTitle>
        <AlertDescription>They leave this folder, so they are no longer in it when it is shared or copied. They can be brought back.</AlertDescription>
      </Alert>
      {!only && (
        <div className="flex flex-wrap items-center gap-2">
          <Label className="shrink-0">What goes</Label>
          <Select value={below} onValueChange={(value) => setBelow(value as string)}>
            <SelectTrigger size="sm" className="w-64" data-slot="below" aria-label="What goes to the floor">
              <SelectValue>{(value: string) => BELOW.find((one) => one[0] === value)?.[1]}</SelectValue>
            </SelectTrigger>
            <SelectContent>
              {BELOW.map(([value, label]) => (
                <SelectItem key={value} value={value}>
                  {label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <span className="text-xs text-muted-foreground">A pick always stays. A file with no rating always stays.</span>
        </div>
      )}
      <FromTo from={listing.folder} to={told?.floor ?? listing.floor} toLabel="The floor" />
      <FileList
        title={`To the floor (${out.toLocaleString()})`}
        rows={(told?.going ?? []).map((one) => ({ name: one.name, to: one.to }))}
        empty={busy ? 'Looking…' : 'Nothing here is rejected. Reject a file with X, then come back.'}
      />
      {told && <Left left={told.left} />}
      <Assurances
        wont={['Nothing is deleted: there is no delete on this page.', 'Nothing is written over: a file whose place on the floor is taken stays here.', 'Each file keeps its name and its folders on the floor, with its notes.']}
        undo="To undo, use Undo in the message that follows, or Bring back from the floor at any time."
      />
    </Card>
  );
}

function BackCard({ action, listing, onDone, onClose, all }: Doing & { action: Extract<Action, { kind: 'back' }>; all: FileRow[] }) {
  const [every, setEvery] = useState(false);
  const only = action.files ? numbers(action.files) : null;
  const asked = only ? { only, back: true, unreject: true } : { back: every, way: 'back' };
  const { told, problem, busy } = usePreview<Swept>(() => post<Swept>('/api/sweep', { ...asked, dry: true }), JSON.stringify(asked));
  const there = all.filter((file) => file.floor).length;
  const back = told?.back ?? 0;
  const confirm = async () => {
    const done = await post<Swept>('/api/sweep', asked);
    onDone({
      message: `Brought ${count(done.back, 'file')} back from the floor`,
      description: listing.folder,
      problems: [...done.left, ...done.notes],
      reveal: { what: 'folder' },
      undo: done.undo,
      moved: true,
    });
  };
  return (
    <Card
      title="Bring back from the floor"
      sentence={
        only
          ? `${count(only.length, 'file')} will come back to where ${only.length === 1 ? 'it was' : 'they were'} in this folder, with ${only.length === 1 ? 'its' : 'their'} notes, and will no longer be marked Reject.`
          : `${count(back, 'file')} will come back from the cutting room floor to where ${back === 1 ? 'it was' : 'they were'} in this folder, with ${back === 1 ? 'its' : 'their'} notes.`
      }
      moves
      confirm={back ? `Bring back ${count(back, 'file')}` : 'Nothing to bring back'}
      disabled={!told || !back}
      busy={busy}
      problem={problem}
      onConfirm={confirm}
      onClose={onClose}
    >
      {!only && (
        <RadioGroup value={every ? 'all' : 'wanted'} onValueChange={(value) => setEvery(value === 'all')} className="gap-2" data-slot="back-what">
          <label className="flex items-start gap-2 text-sm">
            <Radio value="wanted" className="mt-0.5" />
            <span>
              Only what is no longer rejected
              <span className="block text-xs text-muted-foreground">Files you picked, or took the Reject off, since they went to the floor.</span>
            </span>
          </label>
          <label className="flex items-start gap-2 text-sm">
            <Radio value="all" className="mt-0.5" />
            <span>
              Everything of this folder on the floor ({there.toLocaleString()})
              <span className="block text-xs text-muted-foreground">Files still marked Reject come back too, and go again with the next move to the floor.</span>
            </span>
          </label>
        </RadioGroup>
      )}
      <FromTo from={told?.floor ?? listing.floor ?? ''} to={listing.folder} fromLabel="The floor" />
      <FileList
        title={`Coming back (${back.toLocaleString()})`}
        rows={(told?.coming ?? []).map((one) => ({ name: one.name, to: one.to }))}
        empty={busy ? 'Looking…' : there ? 'Nothing on the floor has been un-rejected. Show what is on the floor (Filter), pick what you want back, or choose everything.' : 'Nothing of this folder is on the floor.'}
      />
      {told && <Left left={told.left} />}
      <Assurances wont={['Nothing is deleted.', 'Nothing is written over: a file whose old place is taken stays on the floor.']} undo="To undo, use Undo in the message that follows." />
    </Card>
  );
}

/** The card for whatever was asked for: it says what will happen, and does it only when told to. */
export function ActionCard({ action, all, ...doing }: Doing & { action: Action; all: FileRow[] }) {
  if (action.kind === 'copy') return <CopyCard action={action} all={all} {...doing} />;
  if (action.kind === 'move') return <MoveCard action={action} {...doing} />;
  if (action.kind === 'floor') return <FloorCard action={action} {...doing} />;
  return <BackCard action={action} all={all} {...doing} />;
}
