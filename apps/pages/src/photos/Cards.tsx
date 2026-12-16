import { Badge } from '@constructive-io/ui/badge';
import { Button } from '@constructive-io/ui/button';
import { Checkbox } from '@constructive-io/ui/checkbox';
import { Input } from '@constructive-io/ui/input';
import { Label } from '@constructive-io/ui/label';
import { Radio, RadioGroup } from '@constructive-io/ui/radio-group';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@constructive-io/ui/select';
import { Spinner } from '@constructive-io/ui/spinner';
import { Switch } from '@constructive-io/ui/switch';
import { FolderOpen, Undo2 } from 'lucide-react';
import { type ReactNode, useEffect, useRef, useState } from 'react';

import { get, post, said } from '../shared/api';
import { cn } from '../shared/cn';
import { count } from '../shared/words';
import { Assurances, Card, type Done, FileList, FromTo, Left, MovesFiles, Path, PathField, usable, usePreview } from './cardkit';
import { asideOf, besideSorted, usePage } from './state';
import { type Action, type Batch, type Emptied, type Kept, type OrganizePlan, type SortPlan, type Sorted, type Undone, type Where, thumb } from './types';

type Doing = { onDone(done: Done): void; onClose(): void };

const base = (path: string): string => path.slice(path.lastIndexOf('/') + 1);
const failures = (failed: [string, string][]): string[] => failed.map(([file, why]) => `${base(file)}: ${why}`);

// Sorting ----------------------------------------------------------------------------------------------------

function SortCard({ action, onDone, onClose }: Doing & { action: Extract<Action, { kind: 'sort' }> }) {
  const { prefs, setPrefs } = usePage();
  const [into, setInto] = useState(prefs.into);
  const [where, setWhere] = useState<Where | null>(null);
  const ready = usable(where, into);
  const [again, setAgain] = useState(true);
  const asked = { into: into.trim(), ...(action.photos ? { photos: action.photos } : {}) };
  const { told, problem, busy } = usePreview<SortPlan>(ready ? () => post<SortPlan>('/api/sort/plan', asked) : null, ready ? JSON.stringify(asked) : '');
  const going = told?.sort ?? 0;
  const confirm = async () => {
    const done = action.photos ? await post<Sorted>('/api/done', asked) : await post<Sorted>('/api/sort/apply', asked);
    setPrefs({ into: asked.into });
    if (action.first) asking.done = again;
    onDone({
      message: `Sorted ${count(done.sorted, 'photograph')}`,
      description: [told?.into ?? asked.into, done.aside ? `${count(done.aside, 'other file')} set aside in Duplicates` : '', done.renamed ? `${done.renamed} renamed` : ''].filter(Boolean).join(' · '),
      problems: failures(done.failed),
      reveal: { path: told?.into ?? asked.into },
      undo: done.sorted || done.aside ? done.batch : null,
    });
    action.then?.();
  };
  return (
    <Card
      title={action.photos ? (action.photos.length === 1 ? 'Sort this photograph' : `Sort ${action.photos.length.toLocaleString()} photographs`) : 'Sort everything done'}
      sentence={
        <>
          {told ? count(going, 'photograph') : action.photos ? count(action.photos.length, 'photograph') : 'Every photograph marked done'} will be moved{ready ? <> into <Path>{where!.path}</Path></> : ' into the sorted folder'}, each into a folder for its year, under a name that says
          when it was taken, who is in it and its lasting id{action.photos ? '. Those not marked done yet are marked done' : ''}.
        </>
      }
      moves
      confirm={!ready ? 'Name the sorted folder first' : going ? `Move ${count(going, 'photograph')}` : 'Nothing to sort'}
      disabled={!ready || !told || !going}
      busy={busy}
      problem={problem}
      onConfirm={confirm}
      onClose={onClose}
    >
      <MovesFiles>They leave the folders they are in. It can be undone from the message that follows, and from History at any time.</MovesFiles>
      <PathField label="The sorted folder" purpose="sorted" value={into} onChange={setInto} onWhere={setWhere} />
      <FileList
        title={told ? `To be sorted (${going.toLocaleString()})${told.aside ? ` · ${count(told.aside, 'other file')} of the same photographs set aside` : ''}` : 'To be sorted'}
        rows={(told?.steps ?? []).map((step) => ({ name: base(step.from), to: step.to.startsWith(`${told!.into}/`) ? step.to.slice(told!.into.length + 1) : step.to, hint: `${step.from}\n${step.to}` }))}
        more={told ? Math.max(0, told.sort + told.aside - told.steps.length) : 0}
        empty={busy ? 'Looking…' : !ready ? 'Name the sorted folder to see where each would go.' : action.photos ? 'These are sorted already.' : 'Nothing is marked done and waiting. Mark photographs done first (D on a photograph).'}
      />
      {action.first && (
        <label className="flex items-start gap-2 text-sm" data-slot="done-ask">
          <Checkbox checked={!again} onCheckedChange={(checked) => setAgain(checked !== true)} className="mt-0.5" />
          <span>
            Do not ask again for each photograph
            <span className="block text-xs text-muted-foreground">While this page is open, Done (Enter) then sorts a photograph at once, into this folder. Each can still be undone, from its message or with ⌘Z.</span>
          </span>
        </label>
      )}
      <Assurances
        wont={['Nothing is deleted.', 'Nothing is written over: a name that is taken gets a number.', 'Other files of the same photograph go into Duplicates beside the sorted folder, to be looked over by you.']}
        undo="To undo, use Undo in the message that follows, or History and undo in the Sort &amp; move menu."
      />
    </Card>
  );
}

function ReadyCard({ onDone, onClose }: Doing) {
  const { summary } = usePage();
  const [all, setAll] = useState(false);
  const confirm = async () => {
    const told = await post<{ done: number }>('/api/done/ready', { all });
    onDone({ message: `${count(told.done, 'photograph')} marked done`, description: 'They are waiting to be sorted now: Sort everything done.' });
  };
  return (
    <Card
      title="Mark every ready photograph done"
      sentence={
        <>
          A photograph is ready when every clear face in it is named or set aside. {count(summary.sorting.ready, 'photograph')} with a named face {summary.sorting.ready === 1 ? 'is' : 'are'} ready now. Done only marks them as gone through: no file
          moves until they are sorted.
        </>
      }
      moves={false}
      confirm={all ? 'Mark them all done' : `Mark ${count(summary.sorting.ready, 'photograph')} done`}
      disabled={!all && !summary.sorting.ready}
      onConfirm={confirm}
      onClose={onClose}
    >
      <label className="flex items-start gap-2 text-sm" data-slot="ready-all">
        <Checkbox checked={all} onCheckedChange={(checked) => setAll(checked === true)} className="mt-0.5" />
        <span>
          Those with nobody named in them too
          <span className="block text-xs text-muted-foreground">Landscapes, and photographs whose faces were all set aside. They are sorted under their date alone.</span>
        </span>
      </label>
      <Assurances wont={['No file is moved, copied or renamed by this.']} undo="To take it back for a photograph, open it and choose Not done after all." />
    </Card>
  );
}

// Organizing: everything at once, by a pattern -----------------------------------------------------------------

const WORDS: [string, string][] = [
  ['{year}', 'the year, the decade or “undated”'],
  ['{month}', 'the month, where it is known'],
  ['{day}', 'the day, where it is known'],
  ['{date}', 'the date as finely as it is known'],
  ['{time}', 'the time, where the camera gave it'],
  ['{people}', 'who is in it, left to right'],
  ['{name}', 'the file’s name now'],
  ['{folder}', 'the folder it is in now'],
  ['{camera}', 'the camera that took it'],
];

function OrganizeCard({ action, onDone, onClose }: Doing & { action: Extract<Action, { kind: 'organize' }> }) {
  const { names } = usePage();
  const [rename, setRename] = useState(action.rename);
  const [into, setInto] = useState('');
  const [pattern, setPattern] = useState('');
  const [who, setWho] = useState('');
  const [match, setMatch] = useState('');
  const [where, setWhere] = useState<Where | null>(null);
  const field = useRef<HTMLInputElement>(null);
  const ready = rename || usable(where, into);
  const asked = { rename, into: rename ? '' : into.trim(), pattern: pattern.trim(), who, match: match.trim() };
  const { told, problem, busy } = usePreview<OrganizePlan>(ready ? () => post<OrganizePlan>('/api/organize/plan', asked) : null, ready ? JSON.stringify(asked) : '');
  const going = told?.count ?? 0;
  const usual = rename ? '{date} {people} {name}' : '{year}/{date} {people} {name}';
  const confirm = async () => {
    const done = await post<{ batch: string; moved: number; to: string | null; failed: [string, string][] }>('/api/organize/apply', asked);
    onDone({
      message: `${rename ? 'Renamed' : 'Copied'} ${count(done.moved, 'photograph')}`,
      description: rename ? 'Each where it was, and its record with it.' : (done.to ?? asked.into),
      problems: failures(done.failed),
      reveal: !rename && done.to ? { path: done.to } : undefined,
      undo: done.moved ? done.batch : null,
    });
  };
  const put = (word: string) => {
    const input = field.current;
    const text = pattern || usual;
    const at = input && pattern ? (input.selectionStart ?? text.length) : text.length;
    setPattern(`${text.slice(0, at)}${word}${text.slice(at)}`);
    input?.focus();
  };
  return (
    <Card
      wide
      title={rename ? 'Rename by a pattern' : 'Copy into a folder, by a pattern'}
      sentence={
        rename ? (
          <>{told ? count(going, 'photograph') : 'Each photograph'} will be renamed where it is, to a name the pattern gives it. Its record follows it.</>
        ) : (
          <>
            {told ? count(going, 'photograph') : 'Each photograph'} will be copied{usable(where, into) ? <> into <Path>{where!.path}</Path></> : ' into the folder you name'}, under a name the pattern gives it. The originals are not touched.
          </>
        )
      }
      moves={rename}
      confirm={!ready ? 'Name a folder first' : going ? `${rename ? 'Rename' : 'Copy'} ${count(going, 'photograph')}` : 'Nothing to do'}
      disabled={!ready || !told || !going}
      busy={busy}
      problem={problem}
      onConfirm={confirm}
      onClose={onClose}
    >
      <RadioGroup value={rename ? 'rename' : 'copy'} onValueChange={(value) => setRename(value === 'rename')} className="gap-2" data-slot="organize-how">
        <label className="flex items-start gap-2 text-sm">
          <Radio value="copy" className="mt-0.5" />
          <span>
            Copy into a new folder
            <span className="block text-xs text-muted-foreground">The safe choice: a pattern that turns out wrong costs a folder to remove.</span>
          </span>
        </label>
        <label className="flex items-start gap-2 text-sm">
          <Radio value="rename" className="mt-0.5" />
          <span>
            Rename where they are
            <span className="block text-xs text-muted-foreground">Each stays in its own folder, under a new name.</span>
          </span>
        </label>
      </RadioGroup>
      {rename ? <MovesFiles>The files keep their folders but change their names. It can be undone from the message that follows, and from History.</MovesFiles> : <PathField label="Copy them into this folder" purpose="into" value={into} onChange={setInto} onWhere={setWhere} placeholder="~/Pictures/In order" />}
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="organize-pattern">How each is named</Label>
        <Input id="organize-pattern" ref={field} className="font-mono text-xs" placeholder={usual} autoComplete="off" spellCheck={false} value={pattern} onChange={(event) => setPattern(event.target.value)} data-slot="pattern" />
        <div className="flex flex-wrap gap-1" data-slot="pattern-words">
          {WORDS.map(([word, means]) => (
            <button key={word} type="button" title={`Put in ${means}`} onClick={() => put(word)} className="rounded-sm border bg-muted/50 px-1.5 py-0.5 font-mono text-[11px] outline-none hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring">
              {word}
            </button>
          ))}
        </div>
        <p className="text-xs text-muted-foreground">
          Left empty, it is <span className="font-mono">{usual}</span>. A <span className="font-mono">/</span> makes a folder. The extension is kept.
        </p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="flex flex-col gap-1.5">
          <Label className="text-xs text-muted-foreground">Only photographs of</Label>
          <Select value={who || 'anyone'} onValueChange={(value) => setWho(value === 'anyone' ? '' : (value as string))}>
            <SelectTrigger size="sm" aria-label="Only photographs of">
              <SelectValue>{(value: string) => (value === 'anyone' ? 'Anyone' : value)}</SelectValue>
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="anyone">Anyone</SelectItem>
              {names
                .filter((one) => one.faces)
                .map((one) => (
                  <SelectItem key={one.id} value={one.name}>
                    {one.name}
                  </SelectItem>
                ))}
            </SelectContent>
          </Select>
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="organize-match" className="text-xs text-muted-foreground">
            Only paths that have
          </Label>
          <Input id="organize-match" size="sm" placeholder="part of a path" autoComplete="off" spellCheck={false} value={match} onChange={(event) => setMatch(event.target.value)} />
        </div>
      </div>
      <FileList
        title={told ? `${rename ? 'To be renamed' : 'To be copied'} (${going.toLocaleString()})` : 'The plan'}
        rows={(told?.moves ?? []).map((move) => ({ name: move.name, to: move.target, hint: `${move.from}\n${move.to}` }))}
        more={told ? Math.max(0, told.count - told.moves.length) : 0}
        empty={busy ? 'Looking…' : !ready ? 'Name a folder to see the plan.' : 'Every photograph already has the name the pattern gives it.'}
      />
      <Assurances
        wont={rename ? ['Nothing is deleted.', 'Nothing is written over: two that would get one name are numbered.'] : ['Nothing is moved or removed: the originals stay as they are.', 'Nothing is written over: two that would get one name are numbered.']}
        undo={rename ? 'To undo, use Undo in the message that follows: each is renamed back.' : 'To undo, use Undo in the message that follows: a copy is removed only while it is still the file that was copied.'}
      />
    </Card>
  );
}

// Look-alikes ------------------------------------------------------------------------------------------------

/** Where the lesser copies go: a folder, or the trash. The choice is kept for the next time. */
function useAside(): { field: ReactNode; ready: boolean; where: { trash: true } | { aside: string }; words: ReactNode; keep(): void; trash: boolean } {
  const { prefs, setPrefs, summary } = usePage();
  const [to, setTo] = useState<'aside' | 'trash'>(prefs.asideTo === 'trash' && summary.trash ? 'trash' : 'aside');
  const [aside, setAside] = useState(asideOf(prefs));
  const [where, setWhere] = useState<Where | null>(null);
  const trash = to === 'trash';
  const field = (
    <div className="flex flex-col gap-2" data-slot="aside-where">
      <Label>Where the other copies go</Label>
      <RadioGroup value={to} onValueChange={(value) => setTo(value as 'aside' | 'trash')} className="gap-2">
        <label className="flex items-center gap-2 text-sm">
          <Radio value="aside" /> A folder of duplicates, to look over later
        </label>
        <label className={cn('flex items-center gap-2 text-sm', !summary.trash && 'text-muted-foreground')}>
          <Radio value="trash" disabled={!summary.trash} /> The Trash{!summary.trash && ' (there is none here the engine can use)'}
        </label>
      </RadioGroup>
      {!trash && <PathField label="The duplicates folder" purpose="aside" value={aside} onChange={setAside} onWhere={setWhere} placeholder="~/Pictures/Duplicates" />}
    </div>
  );
  return {
    field,
    trash,
    ready: trash || usable(where, aside),
    where: trash ? { trash: true } : { aside: aside.trim() },
    words: trash ? 'to the Trash' : usable(where, aside) ? <>into <Path>{where!.path}</Path></> : 'into the duplicates folder',
    keep: () => setPrefs({ asideTo: to, ...(trash ? {} : { aside: aside.trim() === besideSorted(prefs.into) ? '' : aside.trim() }) }),
  };
}

const KEPT = ['Nothing is deleted: the other copies are moved, and can be put back.', 'A name, a date or a done mark on a copy is never lost: the copy kept is given them.'];

function keptDone(done: Kept, trash: boolean, aside: string | undefined): Done {
  return {
    message: `${count(done.sets, 'set')} settled: ${count(done.files, 'file')} ${trash ? 'in the Trash' : 'set aside'}`,
    description: [trash ? '' : aside, done.names ? `${count(done.names, 'name')} carried over` : ''].filter(Boolean).join(' · ') || undefined,
    problems: failures(done.failed),
    reveal: !trash && aside && done.files ? { path: aside } : undefined,
    undo: done.files ? done.batch : null,
  };
}

/**
 * What is asked about each time, while this page is open: keeping one copy of a set, and Done when it sorts the
 * photograph at once. Each moves files, so the first of them is shown on a card, which can be told not to ask again.
 */
export const asking = { keep: true, done: true };

function KeepCard({ action, onDone, onClose }: Doing & { action: Extract<Action, { kind: 'keep' }> }) {
  const aside = useAside();
  const [again, setAgain] = useState(true);
  const keeper = action.set.copies.find((copy) => copy.id === action.keeper)!;
  const others = action.set.copies.filter((copy) => copy.id !== action.keeper);
  const confirm = async () => {
    const done = await post<Kept>('/api/alike/keep', { keeper: keeper.id, others: others.map((copy) => copy.id), ...aside.where });
    aside.keep();
    asking.keep = again;
    onDone(keptDone(done, aside.trash, 'aside' in aside.where ? aside.where.aside : undefined));
  };
  return (
    <Card
      title="Keep one copy"
      sentence={
        <>
          <Path>{keeper.name}</Path> is kept, and given every name, date and done mark of the {others.length === 1 ? 'other' : `${others.length} others`}. {others.length === 1 ? 'The other copy is' : 'The other copies are'} moved {aside.words} and taken off
          record.
        </>
      }
      moves
      confirm={aside.ready ? `Keep it, and move ${count(others.length, 'other copy', 'other copies')}` : 'Name the duplicates folder first'}
      disabled={!aside.ready}
      onConfirm={confirm}
      onClose={onClose}
    >
      <div className="flex gap-3" data-slot="keep-copies">
        {[keeper, ...others].map((copy, n) => (
          <figure key={copy.id} className="flex w-28 min-w-0 flex-col gap-1">
            <img alt="" src={thumb(copy.id)} className={cn('aspect-square w-full rounded-md bg-black/90 object-cover', n ? 'opacity-60' : 'ring-2 ring-success ring-offset-2 ring-offset-popover')} />
            <figcaption className="truncate text-xs" title={copy.path}>
              <span className={n ? 'text-muted-foreground' : 'font-medium text-success'}>{n ? 'moved' : 'kept'}</span> · {copy.name}
            </figcaption>
          </figure>
        ))}
      </div>
      {aside.field}
      <label className="flex items-start gap-2 text-sm" data-slot="keep-ask">
        <Checkbox checked={!again} onCheckedChange={(checked) => setAgain(checked !== true)} className="mt-0.5" />
        <span>
          Do not ask again for each set
          <span className="block text-xs text-muted-foreground">While this page is open, Keep then settles a set at once, the same way. Each can still be undone.</span>
        </span>
      </label>
      <Assurances wont={KEPT} undo="To undo, use Undo in the message that follows, or History and undo in the Sort &amp; move menu." />
    </Card>
  );
}

function KeepSureCard({ action, onDone, onClose }: Doing & { action: Extract<Action, { kind: 'keep-sure' }> }) {
  const aside = useAside();
  const sets = action.sets;
  const files = sets.reduce((sum, set) => sum + set.copies.length - 1, 0);
  const confirm = async () => {
    const done = await post<Kept>('/api/alike/keep-sure', aside.where);
    aside.keep();
    onDone(keptDone(done, aside.trash, 'aside' in aside.where ? aside.where.aside : undefined));
  };
  return (
    <Card
      title="Keep the best copy of every sure set"
      sentence={
        <>
          In each of {count(sets.length, 'set')} that are surely one picture, the starred copy is kept and given every name, date and done mark of the others. {count(files, 'other copy', 'other copies')} {files === 1 ? 'is' : 'are'} moved {aside.words} and taken
          off record.
        </>
      }
      moves
      confirm={!aside.ready ? 'Name the duplicates folder first' : sets.length ? `Keep ${count(sets.length, 'best copy', 'best copies')}, move ${count(files, 'other')}` : 'No sure sets'}
      disabled={!aside.ready || !sets.length}
      onConfirm={confirm}
      onClose={onClose}
    >
      <MovesFiles>Sets whose copies differ a little (a caption, a crop, writing) are left for you to choose, one at a time.</MovesFiles>
      {aside.field}
      <FileList
        title={`Kept, and what is moved (${sets.length.toLocaleString()} sets)`}
        rows={sets.map((set) => {
          const best = set.copies.find((copy) => copy.id === set.best)!;
          return { name: `★ ${best.name}`, to: set.copies.filter((copy) => copy.id !== set.best).map((copy) => copy.name).join(', ') };
        })}
        empty="No set is sure. Look for look-alikes first, or choose in each set."
      />
      <Assurances wont={KEPT} undo="To undo, use Undo in the message that follows, or History and undo in the Sort &amp; move menu." />
    </Card>
  );
}

function EmptyCard({ onDone, onClose }: Doing) {
  const { prefs, summary } = usePage();
  const [folder, setFolder] = useState(asideOf(prefs));
  const [where, setWhere] = useState<Where | null>(null);
  const ready = usable(where, folder) && summary.trash;
  const { told, problem, busy } = usePreview<Emptied>(ready ? () => post<Emptied>('/api/alike/empty', { folder: folder.trim() }) : null, ready ? folder.trim() : '');
  const going = told?.trashed ?? 0;
  const confirm = async () => {
    const done = await post<Emptied>('/api/alike/empty', { folder: folder.trim(), apply: true });
    onDone({
      message: `${count(done.trashed, 'file')} moved to the Trash`,
      description: done.keptCount ? `${count(done.keptCount, 'file')} left: not a copy of a photograph kept elsewhere` : folder.trim(),
      undo: done.trashed ? done.batch : null,
    });
  };
  return (
    <Card
      title="Empty the duplicates folder"
      sentence={
        <>
          {told ? count(going, 'file') : 'Every file'} in the folder that {going === 1 ? 'is a copy' : 'are copies'} of a photograph kept elsewhere will be moved to the Trash. Each is checked by its whole hash first; anything else is left where it is.
        </>
      }
      moves
      confirm={!summary.trash ? 'There is no Trash here' : !ready ? 'Name the folder first' : going ? `Move ${count(going, 'file')} to the Trash` : 'Nothing to move'}
      disabled={!ready || !told || !going}
      busy={busy}
      problem={problem ?? (summary.trash ? null : 'There is no trash folder here the engine can move files into.')}
      onConfirm={confirm}
      onClose={onClose}
    >
      <MovesFiles>They go to the Trash, which this page does not empty. Until it is emptied, they can be put back.</MovesFiles>
      <PathField label="The folder of duplicate copies" purpose="empty" must value={folder} onChange={setFolder} onWhere={setWhere} placeholder="~/Pictures/Duplicates" />
      {told && <FromTo rows={[['To the Trash', <span className="font-sans">{count(going, 'file')}</span>], ['Left', <span className="font-sans">{count(told.keptCount, 'file')}</span>]]} />}
      {told && told.kept.length > 0 && <Left title={`${count(told.keptCount, 'file')} will be left where ${told.keptCount === 1 ? 'it is' : 'they are'}`} left={told.kept.map(([file, why]) => `${base(file)}: ${why}`)} />}
      <Assurances wont={['Nothing is removed for good: the Trash is yours to empty.', 'A file that is not a copy of a photograph kept elsewhere is never touched.']} undo="To undo, use Undo in the message that follows, while the files are still in the Trash." />
    </Card>
  );
}

// Keeping what people said ------------------------------------------------------------------------------------

const LAST_FILE = 'media-photos:export-file';
const lastFile = (): string => {
  try {
    return localStorage.getItem(LAST_FILE) ?? '';
  } catch {
    return '';
  }
};

function ExportCard({ onDone, onClose }: Doing) {
  const [file, setFile] = useState(lastFile);
  const [where, setWhere] = useState<Where | null>(null);
  const ready = usable(where, file);
  const confirm = async () => {
    const done = await post<{ written: number; file: string; folder: string }>('/api/export', { file: file.trim() });
    try {
      localStorage.setItem(LAST_FILE, file.trim());
    } catch {
      /* typed again next time */
    }
    onDone({ message: `What was said of ${count(done.written, 'photograph')} written to a file`, description: done.file, reveal: { path: done.folder } });
  };
  return (
    <Card
      title="Export names and dates"
      sentence="Everything a person said of the photographs is written to one file: the people, each face named or set aside, the dates people gave, and what is done. Each photograph is known by its file’s hash, so the file puts it all back on the same photographs anywhere."
      moves={false}
      confirm={ready ? 'Write the file' : 'Name the file first'}
      disabled={!ready}
      onConfirm={confirm}
      onClose={onClose}
    >
      <PathField label="The file to write" purpose="into" file value={file} onChange={setFile} onWhere={setWhere} placeholder="~/Documents/photographs.jsonl" />
      <Assurances wont={['No photograph is moved, copied or changed.', 'No picture is in the file: names, dates and boxes only.']} />
    </Card>
  );
}

function ImportCard({ onDone, onClose }: Doing) {
  const [file, setFile] = useState(lastFile);
  const [where, setWhere] = useState<Where | null>(null);
  const ready = usable(where, file);
  const confirm = async () => {
    const done = await post<{ photos: number; unknown: number; named: number; drawn: number }>('/api/import', { file: file.trim() });
    onDone({
      message: `Put back on ${count(done.photos, 'photograph')}: ${count(done.named, 'face')} named, ${done.drawn} drawn`,
      description: done.unknown ? `${count(done.unknown, 'photograph')} in the file ${done.unknown === 1 ? 'is' : 'are'} not on record here. Add their folder, then import again.` : undefined,
    });
  };
  return (
    <Card
      title="Import names and dates"
      sentence="What an export says is put back onto the photographs on record with the same hash: people, names, dates and done marks. A name goes to the face found in the same place, or is drawn where none is."
      moves={false}
      confirm={ready ? 'Put it back' : 'Name the file first'}
      disabled={!ready}
      onConfirm={confirm}
      onClose={onClose}
    >
      <PathField label="The file an export wrote" purpose="into" file must value={file} onChange={setFile} onWhere={setWhere} placeholder="~/Documents/photographs.jsonl" />
      <Assurances wont={['No file is moved, copied or renamed, unless a sorted photograph’s people change: its name says who is in it.', 'A photograph the file does not mention is left as it is.']} />
    </Card>
  );
}

// Adding, and where things go ---------------------------------------------------------------------------------

function AddCard({ onClose }: Doing) {
  const page = usePage();
  const [folder, setFolder] = useState('');
  const [where, setWhere] = useState<Where | null>(null);
  const ready = usable(where, folder);
  const busy = !!page.job?.running;
  const confirm = async () => {
    await page.start({ what: 'add', folder: folder.trim() });
    onClose();
  };
  return (
    <Card
      title="Add a folder of photographs"
      sentence="Every photograph in the folder, and in the folders in it, is put on record where it is: dated from the camera, the file name or the folder, its faces found and grouped, and each face offered the person it is most like. A folder added before is gone over quickly: only what is new is looked at."
      moves={false}
      confirm={busy ? 'Something else is still going' : ready ? 'Add the folder' : 'Name the folder first'}
      disabled={!ready || busy}
      onConfirm={confirm}
      onClose={onClose}
    >
      <PathField label="The folder to add" purpose="add" must value={folder} onChange={setFolder} onWhere={setWhere} placeholder="~/Pictures/Family" />
      <Assurances wont={['No photograph is moved, copied or changed: they stay where they are.', 'Nothing leaves this machine.']} />
      <p className="text-xs text-muted-foreground">It goes on while you use the page, and says how far it is at the bottom of the window. The first time, the face models (about 40 MB) are downloaded.</p>
    </Card>
  );
}

function FoldersCard({ onClose }: Doing) {
  const { prefs, setPrefs, summary } = usePage();
  const [into, setInto] = useState(prefs.into);
  const [aside, setAside] = useState(prefs.aside);
  const [to, setTo] = useState(prefs.asideTo);
  const [auto, setAuto] = useState(prefs.auto);
  const [intoWhere, setIntoWhere] = useState<Where | null>(null);
  const [asideWhere, setAsideWhere] = useState<Where | null>(null);
  const bad = (into.trim() && intoWhere?.refused) || (aside.trim() && asideWhere?.refused);
  return (
    <Card
      title="Folders and sorting"
      sentence="Where sorted photographs and duplicate copies go. Nothing moves by setting these: each move is still shown on a card first."
      moves={false}
      confirm="Save"
      disabled={!!bad}
      onConfirm={async () => {
        setPrefs({ into: into.trim(), aside: aside.trim(), asideTo: to, auto });
        onClose();
      }}
      onClose={onClose}
    >
      <PathField label="The sorted folder" purpose="sorted" value={into} onChange={setInto} onWhere={setIntoWhere} hint="Done photographs are moved here, each into a folder for its year. Left empty, you are asked when you sort." />
      <PathField label="The duplicates folder" purpose="aside" value={aside} onChange={setAside} onWhere={setAsideWhere} placeholder={besideSorted(into) || '~/Pictures/Duplicates'} hint={`Left empty, it is Duplicates beside the sorted folder${besideSorted(into) ? `: ${besideSorted(into)}` : ''}.`} />
      <div className="flex flex-col gap-2">
        <Label>The lesser copies of a look-alike go</Label>
        <RadioGroup value={to} onValueChange={(value) => setTo(value as 'aside' | 'trash')} className="gap-2">
          <label className="flex items-center gap-2 text-sm">
            <Radio value="aside" /> Into the duplicates folder
          </label>
          <label className={cn('flex items-center gap-2 text-sm', !summary.trash && 'text-muted-foreground')}>
            <Radio value="trash" disabled={!summary.trash} /> To the Trash
          </label>
        </RadioGroup>
      </div>
      <label className="flex cursor-pointer items-start justify-between gap-4 rounded-md border px-3 py-2.5" data-slot="auto-sort">
        <span className="text-sm">
          Sort each photograph as soon as it is marked Done
          <span className="block text-xs text-muted-foreground">
            With this on, Done (Enter) moves the photograph into the sorted folder. The first time while the page is open, a card shows the move and asks; tick “Do not ask again” there and Done then moves each at once. Each move is said in a message, with Undo. With it off, Done only marks, and nothing moves until you sort.
          </span>
        </span>
        <Switch checked={auto} onCheckedChange={setAuto} className="mt-0.5" disabled={!into.trim()} />
      </label>
    </Card>
  );
}

// History, and putting back -----------------------------------------------------------------------------------

const MODES: Record<string, string> = { copy: 'Copied by a pattern', rename: 'Renamed where they were', sort: 'Sorted', aside: 'Set aside', drop: 'Look-alike copies set aside', trash: 'Moved to the Trash' };

const undoneSaid = (told: Undone): Done => ({
  message: `${count(told.undone, 'file')} put back`,
  description: told.failed.length ? undefined : 'Each is where it was.',
  problems: told.failed.map(([file, why]) => `${base(file)}: ${why}`),
});

function useBatches(): { batches: Batch[] | null; problem: string | null; again(): void } {
  const [batches, setBatches] = useState<Batch[] | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [asked, setAsked] = useState(0);
  useEffect(() => {
    let stale = false;
    get<Batch[]>('/api/batches')
      .then((told) => !stale && setBatches(told))
      .catch((error) => !stale && setProblem(said(error)));
    return () => {
      stale = true;
    };
  }, [asked]);
  return { batches, problem, again: () => setAsked((n) => n + 1) };
}

function BatchFacts({ batch }: { batch: Batch }) {
  return (
    <FromTo
      rows={[
        ['When', <span className="font-sans">{batch.doneAt}</span>],
        ['What', <span className="font-sans">{`${MODES[batch.mode] ?? batch.mode}: ${count(batch.files, 'file')}`}</span>],
        [batch.mode === 'copy' ? 'Copies in' : 'Now in', batch.to],
        [batch.mode === 'copy' ? 'Copied from' : 'Back to', batch.from],
      ]}
    />
  );
}

function UndoCard({ action, onDone, onClose }: Doing & { action: Extract<Action, { kind: 'undo' }> }) {
  const { batches, problem } = useBatches();
  const batch = action.batch ?? batches?.find((one) => !one.undone) ?? null;
  const confirm = async () => {
    const told = await post<Undone>('/api/organize/undo', { batch: batch!.batch });
    onDone(undoneSaid(told));
  };
  return (
    <Card
      title={action.batch ? 'Put this batch back' : 'Put back the last batch'}
      sentence={
        batch
          ? batch.mode === 'copy'
            ? `${count(batch.left, 'copy', 'copies')} will be removed: those still the file that was copied. A copy changed since is left where it is. The originals were never touched.`
            : `${count(batch.left, 'file')} will be moved back to where ${batch.left === 1 ? 'it was' : 'they were'}, under the name ${batch.left === 1 ? 'it' : 'they'} had.`
          : batches
            ? 'Nothing has been moved that is not already put back.'
            : 'Looking for the last batch…'
      }
      moves
      confirm={batch ? (batch.mode === 'copy' ? `Remove ${count(batch.left, 'copy', 'copies')}` : `Put ${count(batch.left, 'file')} back`) : 'Nothing to put back'}
      disabled={!batch}
      busy={!batches && !problem}
      problem={problem}
      onConfirm={confirm}
      onClose={onClose}
    >
      {batch && <BatchFacts batch={batch} />}
      <Assurances wont={['Nothing is written over: a file whose old place is taken is left where it is, and said.', 'A copy somebody has changed since is never removed.']} />
      {batch && (batch.mode === 'drop' || batch.mode === 'trash') && <p className="text-xs text-muted-foreground">Copies put back are photographs of their own again once their folder is added.</p>}
    </Card>
  );
}

function HistoryCard({ onClose }: Doing) {
  const page = usePage();
  const { batches, problem, again } = useBatches();
  const [asking, setAsking] = useState<string | null>(null);
  const [doing, setDoing] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const [result, setResult] = useState<Done | null>(null);
  const undo = async (batch: Batch) => {
    setDoing(true);
    setFailed(null);
    try {
      const told = await post<Undone>('/api/organize/undo', { batch: batch.batch });
      setAsking(null);
      setResult({ ...undoneSaid(told), description: `${MODES[batch.mode] ?? batch.mode}, ${batch.doneAt}` });
      again();
      void page.refresh();
    } catch (error) {
      setFailed(said(error));
    } finally {
      setDoing(false);
    }
  };
  return (
    <Card wide title="History and undo" sentence="Every batch of files this moved, copied or renamed, the latest first. Any of them can be put back." moves={false} confirm={null} problem={problem ?? failed} onClose={onClose}>
      {result && (
        <div role="status" className="flex flex-col gap-1 rounded-md border border-success/40 bg-success/10 px-3 py-2 text-sm" data-slot="history-said">
          <span className="font-medium">
            {result.message} <span className="font-normal text-muted-foreground">· {result.description}</span>
          </span>
          {result.problems && result.problems.length > 0 && (
            <span className="text-xs text-warning" data-slot="history-problems">
              {result.problems.length === 1 ? 'One could not be put back' : `${result.problems.length.toLocaleString()} could not be put back`}: {result.problems[0]}
              {result.problems.length > 1 && ` (and ${(result.problems.length - 1).toLocaleString()} more)`}
            </span>
          )}
        </div>
      )}
      {!batches ? (
        <div className="flex items-center gap-2 text-sm text-muted-foreground">
          <Spinner decorative /> Reading what was moved
        </div>
      ) : !batches.length ? (
        <p className="rounded-md border border-dashed px-3 py-6 text-center text-sm text-muted-foreground" data-slot="history-empty">
          Nothing has been moved, copied or renamed yet.
        </p>
      ) : (
        <ul className="flex flex-col divide-y rounded-md border" data-slot="history">
          {batches.map((batch) => (
            <li key={batch.batch} className="flex flex-col gap-2 px-3 py-2.5" data-batch={batch.batch}>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2 text-sm font-medium">
                    {MODES[batch.mode] ?? batch.mode}: {count(batch.files, 'file')}
                    {batch.undone ? (
                      <Badge variant="secondary" size="sm">
                        put back
                      </Badge>
                    ) : batch.left < batch.files ? (
                      <Badge variant="warning" size="sm">
                        {batch.left} not put back
                      </Badge>
                    ) : null}
                  </div>
                  <div className="tabular flex min-w-0 gap-1 text-xs text-muted-foreground" title={batch.to}>
                    <span className="shrink-0">{batch.doneAt} ·</span>
                    <span className="min-w-0 truncate text-left font-mono [direction:rtl]">
                      <bdi>{batch.to}</bdi>
                    </span>
                  </div>
                </div>
                {!batch.undone && asking !== batch.batch && (
                  <>
                    <Button size="xs" variant="ghost" onClick={() => page.reveal({ path: batch.to })} aria-label={`Show in ${page.summary.manager}`} title={`Show in ${page.summary.manager}`}>
                      <FolderOpen />
                    </Button>
                    <Button size="xs" variant="outline" onClick={() => setAsking(batch.batch)} data-slot="history-undo">
                      <Undo2 />
                      Put back…
                    </Button>
                  </>
                )}
              </div>
              {asking === batch.batch && (
                <div className="flex flex-col gap-2 rounded-md bg-muted/50 p-3" data-slot="history-confirm">
                  <BatchFacts batch={batch} />
                  <div className="flex justify-end gap-2">
                    <Button size="xs" variant="outline" onClick={() => setAsking(null)} disabled={doing}>
                      Cancel
                    </Button>
                    <Button size="xs" variant="destructive" onClick={() => void undo(batch)} disabled={doing} data-slot="history-undo-confirm">
                      {doing && <Spinner decorative />}
                      {batch.mode === 'copy' ? `Remove ${count(batch.left, 'copy', 'copies')}` : `Put ${count(batch.left, 'file')} back`}
                    </Button>
                  </div>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

// Saying a lot at once ----------------------------------------------------------------------------------------

function YesAllCard({ action, onDone, onClose }: Doing & { action: Extract<Action, { kind: 'yes-all' }> }) {
  const by = new Map<string, { name: string; faces: string[] }>();
  for (const face of action.faces) {
    if (!face.suggested) continue;
    const held = by.get(face.suggested) ?? { name: face.suggestedName ?? '', faces: [] };
    held.faces.push(face.id);
    by.set(face.suggested, held);
  }
  const confirm = async () => {
    let named = 0;
    let renamed = 0;
    for (const [who, one] of by) {
      const told = await post<{ named: number; renamed?: number }>('/api/name', { faces: one.faces, who });
      named += told.named;
      renamed += told.renamed ?? 0;
    }
    onDone({ message: `${count(named, 'face')} named`, description: renamed ? `${count(renamed, 'sorted photograph')} renamed to say so.` : undefined });
  };
  return (
    <Card
      title={action.who ? `Yes, all of them are ${action.who}` : 'Yes to all shown'}
      sentence={`${count(action.faces.length, 'face')} will be named as suggested, without being looked at one by one. A wrong one can be set right on its photograph.`}
      moves={false}
      confirm={`Name ${count(action.faces.length, 'face')}`}
      disabled={!action.faces.length}
      onConfirm={confirm}
      onClose={onClose}
    >
      <FileList title="Who they will be" rows={[...by.values()].map((one) => ({ name: one.name, to: count(one.faces.length, 'face') }))} />
      <Assurances wont={['No file is moved, unless a sorted photograph’s people change: its name says who is in it, so it is renamed where it is.']} />
    </Card>
  );
}

/** The card for whatever was asked for: it says what will happen, and does it only when told to. */
export function ActionCard({ action, ...doing }: Doing & { action: Action }) {
  if (action.kind === 'sort') return <SortCard action={action} {...doing} />;
  if (action.kind === 'ready') return <ReadyCard {...doing} />;
  if (action.kind === 'organize') return <OrganizeCard action={action} {...doing} />;
  if (action.kind === 'keep') return <KeepCard action={action} {...doing} />;
  if (action.kind === 'keep-sure') return <KeepSureCard action={action} {...doing} />;
  if (action.kind === 'empty') return <EmptyCard {...doing} />;
  if (action.kind === 'export') return <ExportCard {...doing} />;
  if (action.kind === 'import') return <ImportCard {...doing} />;
  if (action.kind === 'history') return <HistoryCard {...doing} />;
  if (action.kind === 'add') return <AddCard {...doing} />;
  if (action.kind === 'folders') return <FoldersCard {...doing} />;
  if (action.kind === 'undo') return <UndoCard action={action} {...doing} />;
  return <YesAllCard action={action} {...doing} />;
}
