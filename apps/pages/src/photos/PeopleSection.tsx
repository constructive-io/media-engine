import { Button } from '@constructive-io/ui/button';
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@constructive-io/ui/empty';
import { Input } from '@constructive-io/ui/input';
import { Spinner } from '@constructive-io/ui/spinner';
import { ArrowLeft, CheckCheck, Images, Search, Users } from 'lucide-react';
import { useEffect, useState } from 'react';

import { get, post, said } from '../shared/api';
import { say } from '../view/result';
import { Editable, FaceThumb } from './bits';
import { refused, useKeys, usePage } from './state';
import { type FaceOf, type Person, count } from './types';

function FaceWall({ faces, slot }: { faces: FaceOf[]; slot: string }) {
  const page = usePage();
  const photos = faces.map((face) => face.photo);
  return (
    <div className="flex flex-wrap gap-1.5" data-slot={slot}>
      {faces.map((face, at) => (
        <button key={face.id} type="button" title="See the photograph it is in" aria-label="See the photograph it is in" data-face={face.id} onClick={() => page.look(photos, at)} className="rounded-md outline-none transition-transform hover:scale-105 focus-visible:ring-2 focus-visible:ring-ring">
          <FaceThumb id={face.id} className="size-16" />
        </button>
      ))}
    </div>
  );
}

/** One person: what they are called, here and in file names, every face of theirs, and the faces offered to be. */
function PersonView({ person, onBack }: { person: Person; onBack(): void }) {
  const page = usePage();
  const [named, setNamed] = useState<FaceOf[] | null>(null);
  const [suggested, setSuggested] = useState<FaceOf[]>([]);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    let stale = false;
    Promise.all([get<FaceOf[]>('/api/faces', { kind: 'named', person: person.id, limit: 600 }), get<FaceOf[]>('/api/faces', { kind: 'suggested', person: person.id, limit: 600 })])
      .then(([theirs, offered]) => {
        if (stale) return;
        setNamed(theirs);
        setSuggested(offered);
      })
      .catch((error) => !stale && setProblem(said(error)));
    return () => {
      stale = true;
    };
  }, [person.id, page.version]);

  useKeys((key) => {
    if (key !== 'Escape') return;
    onBack();
    return true;
  }, !page.covered);

  const save = async (change: { name?: string; short?: string }) => {
    try {
      const told = await post<{ short: string; renamed: number }>('/api/person', { person: person.id, name: change.name ?? '', short: change.short ?? person.short ?? '' });
      say.success({
        message: change.name ? `Now called ${change.name}` : `${told.short} in file names`,
        description: told.renamed ? `${count(told.renamed, 'sorted photograph')} renamed to say so.` : undefined,
      });
      await page.refresh();
    } catch (error) {
      refused(error);
    }
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto" data-slot="person">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
        <Button variant="ghost" size="sm" onClick={onBack} data-slot="person-back">
          <ArrowLeft />
          People
        </Button>
        <FaceThumb id={person.faceId} round className="size-14" />
        <div className="flex min-w-0 flex-col">
          <Editable label="Name" value={person.name} onSave={(name) => (name ? save({ name }) : undefined)} className="text-lg font-semibold" />
          <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <span className="shrink-0">In file names</span>
            <Editable label="What they are called in file names" value={person.short ?? ''} placeholder={person.defaultShort} onSave={(short) => save({ short })} mono />
          </div>
        </div>
        <span className="grow" />
        <Button variant="outline" size="sm" onClick={() => page.go('photos', { who: person.id })} data-slot="person-photos">
          <Images />
          Their photographs
        </Button>
      </div>
      {problem && <p className="text-sm text-destructive">{problem}</p>}
      {!named && !problem ? (
        <div className="flex items-center gap-2 text-sm text-muted-foreground">
          <Spinner decorative /> Reading their faces
        </div>
      ) : (
        <>
          {suggested.length > 0 && (
            <section className="flex flex-col gap-2 rounded-lg border border-dashed border-warning/70 bg-warning/5 p-3">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
                <h3 className="text-sm font-medium">{count(suggested.length, 'face')} suggested to be theirs</h3>
                <span className="grow" />
                <Button size="sm" variant="outline" onClick={() => page.go('faces', undefined, 'suggested')} data-slot="person-confirm">
                  Go through them
                </Button>
                <Button size="sm" onClick={() => page.act({ kind: 'yes-all', faces: suggested, who: person.name })} data-slot="person-yes-all">
                  <CheckCheck />
                  Yes, all {suggested.length}…
                </Button>
              </div>
              <FaceWall faces={suggested} slot="person-suggested" />
            </section>
          )}
          <section className="flex flex-col gap-2">
            <h3 className="text-xs font-medium text-muted-foreground">{count(named?.length ?? 0, 'face')} named, the latest photographs first</h3>
            {named?.length ? <FaceWall faces={named} slot="person-named" /> : <p className="text-sm text-muted-foreground">No face is named as theirs yet.</p>}
          </section>
        </>
      )}
    </div>
  );
}

/** Everyone with a face named or suggested: each a card to open. */
export function PeopleSection() {
  const page = usePage();
  const [people, setPeople] = useState<Person[] | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [text, setText] = useState('');

  useEffect(() => {
    let stale = false;
    get<Person[]>('/api/people')
      .then((told) => !stale && setPeople(told))
      .catch((error) => !stale && setProblem(said(error)));
    return () => {
      stale = true;
    };
  }, [page.version]);

  if (problem) return <p className="text-sm text-destructive">{problem}</p>;
  if (!people)
    return (
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <Spinner decorative /> Reading who is named
      </div>
    );
  const person = people.find((one) => one.id === open);
  if (person) return <PersonView person={person} onBack={() => setOpen(null)} />;
  if (!people.length)
    return (
      <div className="flex min-h-0 flex-1 items-center justify-center rounded-lg border border-dashed">
        <Empty data-slot="empty-people">
          <EmptyHeader>
            <EmptyMedia variant="icon">
              <Users />
            </EmptyMedia>
            <EmptyTitle>Nobody is named yet</EmptyTitle>
            <EmptyDescription>Name a group of faces at once, or a face on its photograph. Everyone named is listed here.</EmptyDescription>
          </EmptyHeader>
          <EmptyContent>
            <Button size="sm" onClick={() => page.go('faces', undefined, 'groups')}>
              Name faces
            </Button>
          </EmptyContent>
        </Empty>
      </div>
    );
  const word = text.trim().toLowerCase();
  const shown = people.filter((one) => !word || one.name.toLowerCase().includes(word));
  return (
    <>
      <div className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-2 text-xs text-muted-foreground">
        <span>{count(people.length, 'person', 'people')}, those with the most faces first. Open one to change what they are called.</span>
        <span className="grow" />
        {people.length > 8 && (
          <div className="relative w-56">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
            <Input size="sm" className="ps-8" placeholder="Find someone" aria-label="Find someone" value={text} onChange={(event) => setText(event.target.value)} />
          </div>
        )}
      </div>
      <div className="-mx-1 min-h-0 flex-1 overflow-y-auto px-1 pb-1">
        <div className="grid grid-cols-[repeat(auto-fill,minmax(15rem,1fr))] gap-3" data-slot="people">
          {shown.map((one) => (
            <button
              key={one.id}
              type="button"
              data-person={one.name}
              onClick={() => setOpen(one.id)}
              className="flex items-center gap-3 rounded-lg border bg-card p-3 text-left outline-none transition-colors hover:bg-muted/60 focus-visible:ring-2 focus-visible:ring-ring"
            >
              <FaceThumb id={one.faceId} round className="size-14" />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-semibold">{one.name}</span>
                <span className="tabular block text-xs text-muted-foreground">
                  {one.faces.toLocaleString()} named
                  {one.suggested > 0 && <span className="text-warning"> · {one.suggested.toLocaleString()} to confirm</span>}
                </span>
              </span>
            </button>
          ))}
        </div>
        {!shown.length && <p className="py-8 text-center text-sm text-muted-foreground">Nobody here is called that.</p>}
      </div>
    </>
  );
}
