import { Button } from '@constructive-io/ui/button';
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@constructive-io/ui/dropdown-menu';
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@constructive-io/ui/empty';
import { Kbd } from '@constructive-io/ui/kbd';
import { Popover, PopoverContent, PopoverTrigger } from '@constructive-io/ui/popover';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@constructive-io/ui/select';
import { Spinner } from '@constructive-io/ui/spinner';
import { ToggleGroup, ToggleGroupItem } from '@constructive-io/ui/toggle-group';
import { Check, CheckCheck, Ellipsis, EyeOff, Image, PartyPopper, RefreshCw, UserRoundSearch, Users, X } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';

import { get, post, said } from '../shared/api';
import { cn } from '../shared/cn';
import { Tip } from '../view/bits';
import { say } from '../view/result';
import { FaceThumb, NamePicker } from './bits';
import { useFaceActions } from './faces';
import { SectionTools, letGo, enterIsFree, refused, useKeys, usePage } from './state';
import { type FaceOf, type Group, type Person, count } from './types';

/** A group of faces that look like one person: named at once, less the faces clicked to leave them out. */
function GroupCard({ group, onGone }: { group: Group; onGone(): void }) {
  const page = usePage();
  const [out, setOut] = useState<Set<string>>(new Set());
  const [naming, setNaming] = useState(false);
  const [busy, setBusy] = useState(false);
  const act = useFaceActions();
  const like = group.like ? page.names.find((one) => one.name === group.like) : undefined;
  const staying = group.faceIds.filter((id) => !out.has(id));
  const hidden = group.faces - group.faceIds.length;

  const name = async (who: string, isNew: boolean, label: string) => {
    setNaming(false);
    setBusy(true);
    try {
      const told = await post<{ named: number; suggested: number; renamed?: number }>('/api/name-group', { group: group.number, who, new: isNew, leaveOut: [...out] });
      say.success({ message: `${count(told.named, 'face')} named ${label}`, description: told.suggested ? `${count(told.suggested, 'more face')} suggested to confirm.` : undefined });
      onGone();
      await page.refresh();
    } catch (error) {
      refused(error);
    } finally {
      setBusy(false);
    }
  };
  const nobody = async () => {
    setBusy(true);
    if (await act.ignore(staying)) onGone();
    setBusy(false);
  };

  return (
    <article className={cn('flex flex-col gap-3 rounded-lg border bg-card p-3 transition-opacity', busy && 'pointer-events-none opacity-60')} data-slot="group" data-group={group.number}>
      <header className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <div className="min-w-0 flex-1">
          <div className="text-sm font-semibold">
            {count(group.faces, 'face')}
            {out.size > 0 && <span className="font-normal text-muted-foreground"> · {out.size} left out</span>}
          </div>
          <div className="text-xs text-muted-foreground">{group.like ? `Most look like ${group.like}` : 'Nobody has said who this is'}</div>
        </div>
        {like && (
          <Button size="sm" onClick={() => void name(like.id, false, like.name)} data-slot="group-yes">
            <Check />
            Yes, {like.name.split(' ')[0]}
          </Button>
        )}
        <Popover open={naming} onOpenChange={setNaming}>
          <PopoverTrigger asChild>
            <Button size="sm" variant={like ? 'outline' : 'default'} data-slot="group-name">
              {like ? 'Someone else…' : 'Name them…'}
            </Button>
          </PopoverTrigger>
          <PopoverContent align="end" className="w-72 p-3">
            <NamePicker names={page.names} onPick={(who, isNew, label) => void name(who, isNew, label)} />
          </PopoverContent>
        </Popover>
        <Tip text="Strangers in a crowd, or not faces: set the group aside">
          <Button size="sm" variant="ghost" onClick={() => void nobody()} data-slot="group-nobody">
            <EyeOff />
            Nobody to name
          </Button>
        </Tip>
      </header>
      <div className="flex flex-wrap gap-1.5">
        {group.faceIds.map((id) => (
          <button
            key={id}
            type="button"
            aria-pressed={out.has(id)}
            aria-label={out.has(id) ? 'Left out. Click to put it back in' : 'Click to leave this face out'}
            title={out.has(id) ? 'Left out: click to put it back in' : 'Does not belong? Click to leave it out'}
            data-face={id}
            onClick={() =>
              setOut((was) => {
                const next = new Set(was);
                if (next.has(id)) next.delete(id);
                else next.add(id);
                return next;
              })
            }
            className="relative rounded-md outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <FaceThumb id={id} className={cn('size-16 transition-opacity', out.has(id) && 'opacity-25 grayscale')} />
            {out.has(id) && <X className="absolute inset-0 m-auto size-6 text-destructive" strokeWidth={3} />}
          </button>
        ))}
        {hidden > 0 && <span className="flex size-16 items-center justify-center rounded-md border border-dashed text-xs text-muted-foreground">+{hidden.toLocaleString()}</span>}
      </div>
    </article>
  );
}

function Groups() {
  const page = usePage();
  const [groups, setGroups] = useState<Group[] | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [gone, setGone] = useState<Set<number>>(new Set());
  const [grouping, setGrouping] = useState(false);

  useEffect(() => {
    let stale = false;
    get<Group[]>('/api/groups')
      .then((told) => {
        if (stale) return;
        setGroups(told);
        setGone(new Set());
        setProblem(null);
      })
      .catch((error) => !stale && setProblem(said(error)));
    return () => {
      stale = true;
    };
  }, [page.version]);

  const regroup = async () => {
    setGrouping(true);
    try {
      const told = await post<{ groups: number; suggested: number }>('/api/regroup', {});
      say.success({ message: `${count(told.groups, 'group')} to name`, description: `${count(told.suggested, 'face')} suggested to confirm.` });
      await page.refresh();
    } catch (error) {
      refused(error);
    } finally {
      setGrouping(false);
    }
  };

  const shown = (groups ?? []).filter((group) => !gone.has(group.number));
  if (problem) return <p className="text-sm text-destructive">{problem}</p>;
  if (!groups)
    return (
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <Spinner decorative /> Reading the groups
      </div>
    );
  return (
    <>
      <div className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
        <span>
          {count(shown.length, 'group')} of faces that look like one person, the largest first. Name a group at once; click a face that does not belong to leave it out.
        </span>
        <span className="grow" />
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="ghost" size="icon-xs" aria-label="More for groups" data-slot="groups-more">
              {grouping ? <Spinner decorative /> : <Ellipsis />}
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-72">
            <DropdownMenuItem onClick={() => void regroup()} data-slot="regroup">
              <RefreshCw />
              Group the unnamed faces again
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
      {shown.length ? (
        <div className="-mx-1 flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto px-1 pb-1" data-slot="groups">
          {shown.map((group) => (
            <GroupCard key={group.number} group={group} onGone={() => setGone((was) => new Set(was).add(group.number))} />
          ))}
        </div>
      ) : (
        <div className="flex min-h-0 flex-1 items-center justify-center rounded-lg border border-dashed">
          <Empty data-slot="empty-groups">
            <EmptyHeader>
              <EmptyMedia variant="icon">{page.summary.faces ? <PartyPopper /> : <Users />}</EmptyMedia>
              <EmptyTitle>No groups to name</EmptyTitle>
              <EmptyDescription>
                {page.summary.faces ? 'Every clear face is named, suggested to be someone, or alone. Faces that are alone are named on their photographs.' : 'No faces have been found yet. They are looked for when a folder is added.'}
              </EmptyDescription>
            </EmptyHeader>
            {page.summary.suggested > 0 && <EmptyContent className="text-sm text-muted-foreground">{count(page.summary.suggested, 'face')} suggested to confirm: see Suggestions, above.</EmptyContent>}
          </Empty>
        </div>
      )}
    </>
  );
}

function Suggestions() {
  const page = usePage();
  const [who, setWho] = useState('');
  const [people, setPeople] = useState<Person[]>([]);
  const [faces, setFaces] = useState<FaceOf[] | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [focus, setFocus] = useState(0);
  const grid = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let stale = false;
    Promise.all([get<Person[]>('/api/people'), get<FaceOf[]>('/api/faces', { kind: 'suggested', person: who, limit: 120 })])
      .then(([everyone, told]) => {
        if (stale) return;
        setPeople(everyone.filter((one) => one.suggested));
        setFaces(told);
        setProblem(null);
      })
      .catch((error) => !stale && setProblem(said(error)));
    return () => {
      stale = true;
    };
  }, [who, page.version]);
  useEffect(() => setFocus(0), [who]);
  useEffect(() => {
    if (faces && focus >= faces.length && faces.length) setFocus(faces.length - 1);
  }, [faces, focus]);
  useEffect(() => {
    grid.current?.querySelector(`[data-at="${focus}"]`)?.scrollIntoView({ block: 'nearest' });
  }, [focus]);

  const answer = useCallback(
    async (at: number, what: 'yes' | 'no' | 'ignore') => {
      const face = faces?.[at];
      if (!face) return;
      // Gone at once: the answer is on its way, and the next face is under the keys.
      setFaces((was) => was?.filter((one) => one.id !== face.id) ?? was);
      try {
        const told =
          what === 'yes' ? await post<{ renamed?: number }>('/api/name', { faces: [face.id], who: face.suggested }) : what === 'no' ? await post<{ renamed?: number }>('/api/refuse', { faces: [face.id] }) : await post<{ renamed?: number }>('/api/ignore', { faces: [face.id] });
        if (told.renamed) say.success({ message: `${count(told.renamed, 'sorted photograph')} renamed`, description: 'Its name says who is in it, so it changed with them.' });
      } catch (error) {
        refused(error);
      }
      await page.refresh();
    },
    [faces, page],
  );

  const columns = () => {
    const cells = [...(grid.current?.querySelectorAll<HTMLElement>('[data-at]') ?? [])];
    return Math.max(1, cells.filter((cell) => cell.offsetTop === cells[0]?.offsetTop).length);
  };
  useKeys((key, event) => {
    if (event.metaKey || event.ctrlKey || !faces?.length) return;
    if (key === 'y') void answer(focus, 'yes');
    else if (key === 'n') void answer(focus, 'no');
    else if (key === 'i') void answer(focus, 'ignore');
    else if (key === 'ArrowRight') setFocus((at) => Math.min(at + 1, faces.length - 1));
    else if (key === 'ArrowLeft') setFocus((at) => Math.max(at - 1, 0));
    else if (key === 'ArrowDown') setFocus((at) => Math.min(at + columns(), faces.length - 1));
    else if (key === 'ArrowUp') setFocus((at) => Math.max(at - columns(), 0));
    else if (key === 'Enter' && enterIsFree(event)) page.look([faces[focus].photo], 0);
    else return;
    return true;
  }, !page.covered);

  if (problem) return <p className="text-sm text-destructive">{problem}</p>;
  if (!faces)
    return (
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <Spinner decorative /> Reading the suggestions
      </div>
    );
  const person = people.find((one) => one.id === who);
  return (
    <>
      <div className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-2 text-xs text-muted-foreground">
        <Select value={who || 'everyone'} onValueChange={(value) => setWho(value === 'everyone' ? '' : (value as string))}>
          <SelectTrigger size="sm" className="w-56" aria-label="Whose suggestions" data-slot="suggest-who">
            <SelectValue>{(value: string) => (value === 'everyone' ? `Everyone (${page.summary.suggested.toLocaleString()})` : `${people.find((one) => one.id === value)?.name ?? 'Someone'} (${people.find((one) => one.id === value)?.suggested ?? 0})`)}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="everyone">Everyone ({page.summary.suggested.toLocaleString()})</SelectItem>
            {people.map((one) => (
              <SelectItem key={one.id} value={one.id}>
                {one.name} ({one.suggested.toLocaleString()})
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <span className="flex flex-wrap items-center gap-x-3 gap-y-1 max-md:hidden">
          <span className="flex items-center gap-1">
            <Kbd>Y</Kbd> yes
          </span>
          <span className="flex items-center gap-1">
            <Kbd>N</Kbd> no
          </span>
          <span className="flex items-center gap-1">
            <Kbd>I</Kbd> not a face
          </span>
          <span className="flex items-center gap-1">
            <Kbd>←</Kbd>
            <Kbd>→</Kbd> move
          </span>
          <span className="flex items-center gap-1">
            <Kbd>Enter</Kbd> see the photograph
          </span>
        </span>
        <span className="grow" />
        <Button variant="outline" size="sm" disabled={!faces.length} onClick={() => page.act({ kind: 'yes-all', faces, who: person?.name ?? null })} data-slot="yes-all">
          <CheckCheck />
          Yes to all {faces.length} shown…
        </Button>
      </div>
      {faces.length ? (
        <div ref={grid} className="-mx-1 min-h-0 flex-1 overflow-y-auto px-1 pb-1" data-slot="suggestions">
          <div className="grid grid-cols-[repeat(auto-fill,minmax(8.5rem,1fr))] gap-3">
            {faces.map((face, at) => (
              <div
                key={face.id}
                data-at={at}
                data-face={face.id}
                data-focus={at === focus ? '' : undefined}
                onMouseDown={() => setFocus(at)}
                className={cn('group/face flex flex-col gap-2 rounded-lg border bg-card p-2 transition-shadow', at === focus && 'border-primary ring-2 ring-primary/40')}
              >
                <button type="button" className="relative overflow-hidden rounded-md outline-none focus-visible:ring-2 focus-visible:ring-ring" title="See the photograph it is in" aria-label="See the photograph it is in" onClick={() => page.look([face.photo], 0)}>
                  <FaceThumb id={face.id} className="aspect-square w-full" />
                  <span className="absolute right-1 bottom-1 flex size-6 items-center justify-center rounded-full bg-black/60 text-white opacity-0 transition-opacity group-hover/face:opacity-100">
                    <Image className="size-3.5" />
                  </span>
                </button>
                <div className="flex items-baseline justify-between gap-2 px-0.5">
                  <span className="min-w-0 truncate text-sm font-medium">{face.suggestedName}?</span>
                  <span className="tabular shrink-0 text-xs text-muted-foreground" title="How alike it is to their named faces">
                    {face.likeness != null ? `${Math.round(face.likeness * 100)}%` : ''}
                  </span>
                </div>
                <div className="flex gap-1.5">
                  <Button size="xs" className="flex-1" onClick={() => void answer(at, 'yes')} data-answer="yes" aria-label={`Yes, ${face.suggestedName}`}>
                    <Check />
                    Yes
                  </Button>
                  <Button size="xs" variant="outline" className="flex-1" onClick={() => void answer(at, 'no')} data-answer="no" aria-label={`Not ${face.suggestedName}`}>
                    <X />
                    No
                  </Button>
                </div>
              </div>
            ))}
          </div>
        </div>
      ) : (
        <div className="flex min-h-0 flex-1 items-center justify-center rounded-lg border border-dashed">
          <Empty data-slot="empty-suggestions">
            <EmptyHeader>
              <EmptyMedia variant="icon">
                <UserRoundSearch />
              </EmptyMedia>
              <EmptyTitle>Nothing to confirm</EmptyTitle>
              <EmptyDescription>Each unnamed face is offered the person whose named faces it is most like. Name more faces, in Groups or on a photograph, and the rest are suggested here.</EmptyDescription>
            </EmptyHeader>
          </Empty>
        </div>
      )}
    </>
  );
}

/** The faces nobody has named: in groups to name at once, or one at a time with who each was offered to be. */
export function FacesSection({ part, onPart }: { part: 'groups' | 'suggested'; onPart(part: 'groups' | 'suggested'): void }) {
  const { summary } = usePage();
  return (
    <>
      <SectionTools>
        <ToggleGroup variant="outline" size="sm" value={[part]} aria-label="Groups, or suggestions" onClick={letGo} onValueChange={(values: string[]) => values[0] && onPart(values[0] as 'groups' | 'suggested')}>
          <ToggleGroupItem value="groups" data-part="groups">
            Groups
            <span className="tabular text-xs text-muted-foreground">{summary.groups.toLocaleString()}</span>
          </ToggleGroupItem>
          <ToggleGroupItem value="suggested" data-part="suggested">
            Suggestions
            <span className="tabular text-xs text-muted-foreground">{summary.suggested.toLocaleString()}</span>
          </ToggleGroupItem>
        </ToggleGroup>
      </SectionTools>
      {part === 'groups' ? <Groups /> : <Suggestions />}
    </>
  );
}
