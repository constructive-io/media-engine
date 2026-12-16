import { Badge } from '@constructive-io/ui/badge';
import { Button } from '@constructive-io/ui/button';
import { Checkbox } from '@constructive-io/ui/checkbox';
import { Input } from '@constructive-io/ui/input';
import { Label } from '@constructive-io/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@constructive-io/ui/select';
import { ToggleGroup, ToggleGroupItem } from '@constructive-io/ui/toggle-group';
import { ThumbsDown, ThumbsUp, Undo2 } from 'lucide-react';
import { useId, useState } from 'react';

import { Tip } from './Tip';
import { clock } from './time';

// What is said of something the engine made is a media note (docs/MEDIA-NOTES.md): a thumb, a comment, or
// both. These two pieces are how every page takes one and lists the ones that stand.

/** A note as the engine tells a page of it. */
export type NoteTold = {
  id: string;
  scope: string;
  kind: string;
  by: string;
  sign: number | null;
  value: { text?: string; label?: string; stars?: number } | null;
  why: string | null;
  whole: boolean;
  decision?: string | null;
  conv?: string | null;
  spans?: [number | null, number | null][];
  file?: string;
  number?: number;
};

/** Where a note can be kept: its name, and a sentence on what keeping it there means. */
export type NoteScope = { id: string; label: string; help: string; whole?: string };

export type NoteAsked = { thumb: -1 | 0 | 1; text: string; scope: string; about: string; whole: boolean };

/**
 * A thumb up, a thumb down and a comment. That is all there is until one of them is started; then it asks
 * where the note is kept, which choice it is about, and of which stretch.
 */
export function NotesBar({
  scopes,
  abouts,
  about,
  stretch,
  onMark,
  onKeep,
}: {
  scopes: NoteScope[];
  /** The choices a note can be about, and the one to offer first. */
  abouts: string[];
  about: string;
  /** The stretch the note is of, in words, and whether one is marked. */
  stretch: { said: string; marked: boolean };
  /** Mark where the stretch starts or ends at the player's place, or clear it. */
  onMark(end: 'in' | 'out' | 'clear'): void;
  /** Keep the note; true when it was kept, so the bar empties. */
  onKeep(note: NoteAsked): Promise<boolean>;
}) {
  const [thumb, setThumb] = useState<-1 | 0 | 1>(0);
  const [text, setText] = useState('');
  const [scope, setScope] = useState(scopes[0].id);
  const [chosen, setChosen] = useState<string | null>(null);
  const [whole, setWhole] = useState(false);
  const [keeping, setKeeping] = useState(false);
  const ids = useId();
  const started = thumb !== 0 || text.trim() !== '';
  const where = scopes.find((one) => one.id === scope) ?? scopes[0];

  const clear = () => {
    setThumb(0);
    setText('');
    setScope(scopes[0].id);
    setChosen(null);
    setWhole(false);
    onMark('clear');
  };
  const keep = async () => {
    if (!started || keeping) return;
    setKeeping(true);
    try {
      if (await onKeep({ thumb, text: text.trim(), scope, about: chosen ?? about, whole: whole && !!where.whole })) clear();
    } finally {
      setKeeping(false);
    }
  };

  return (
    <div className="flex flex-col gap-3" data-slot="notes-bar">
      <div className="flex items-center gap-2">
        <Tip text="Thumb up">
          <Button
            variant={thumb === 1 ? 'default' : 'outline'}
            size="icon-sm"
            aria-label="Thumb up"
            aria-pressed={thumb === 1}

            onClick={() => setThumb(thumb === 1 ? 0 : 1)}
          >
            <ThumbsUp />
          </Button>
        </Tip>
        <Tip text="Thumb down">
          <Button
            variant={thumb === -1 ? 'destructive' : 'outline'}
            size="icon-sm"
            aria-label="Thumb down"
            aria-pressed={thumb === -1}

            onClick={() => setThumb(thumb === -1 ? 0 : -1)}
          >
            <ThumbsDown />
          </Button>
        </Tip>
        <Input
          className="min-w-0 flex-1"
          placeholder="Say why…"
          aria-label="Say why"
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter') void keep();
            if (event.key === 'Escape') (event.target as HTMLElement).blur();
          }}
        />
      </div>
      {started && (
        <div className="flex flex-col gap-3 rounded-lg border bg-muted/30 p-3" data-slot="notes-more">
          <div className="flex flex-col gap-1.5">
            <ToggleGroup
              variant="outline"
              size="sm"
              value={[scope]}
              onValueChange={(values: string[]) => values[0] && setScope(values[0])}
              aria-label="Where the note is kept"
            >
              {scopes.map((one) => (
                <ToggleGroupItem key={one.id} value={one.id} className="flex-1 px-2 text-xs">
                  {one.label}
                </ToggleGroupItem>
              ))}
            </ToggleGroup>
            <p className="text-xs text-muted-foreground">{where.help}</p>
          </div>
          <div className="flex items-center gap-2">
            <Label htmlFor={`${ids}-about`} className="shrink-0 text-xs text-muted-foreground">
              It is about the
            </Label>
            <Select value={chosen ?? about} onValueChange={(value) => setChosen(value as string)}>
              <SelectTrigger id={`${ids}-about`} size="sm" className="w-36">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {abouts.map((one) => (
                  <SelectItem key={one} value={one}>
                    {one}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="text-muted-foreground">Of {stretch.said}</span>
            <span className="grow" />
            <Tip text="The stretch starts where the player is" keys="I">
              <Button variant="ghost" size="xs" onClick={() => onMark('in')}>
                Mark in
              </Button>
            </Tip>
            <Tip text="The stretch ends where the player is" keys="O">
              <Button variant="ghost" size="xs" onClick={() => onMark('out')}>
                Mark out
              </Button>
            </Tip>
            {stretch.marked && (
              <Button variant="ghost" size="xs" onClick={() => onMark('clear')}>
                Clear
              </Button>
            )}
          </div>
          {where.whole && (
            <label className="flex items-start gap-2 text-xs">
              <Checkbox checked={whole} onCheckedChange={(checked) => setWhole(checked === true)} className="mt-0.5" />
              <span>{where.whole}</span>
            </label>
          )}
          <div className="flex justify-end gap-2">
            <Button variant="ghost" size="sm" onClick={clear}>
              Cancel
            </Button>
            <Button size="sm" onClick={() => void keep()} disabled={keeping}>
              Keep the note
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

/** The notes that stand on something, each with a way to take it back. */
export function NotesList({ notes, scopes, onTakeBack }: { notes: NoteTold[]; scopes: Record<string, string>; onTakeBack(note: NoteTold): void }) {
  if (!notes.length) return null;
  return (
    <ul className="flex flex-col divide-y" data-slot="notes-list">
      {notes.map((note) => {
        const text = note.value?.text || note.why || '';
        const what =
          note.kind === 'moment' && note.value?.label === 'pick'
            ? null
            : [note.kind, note.value?.label, note.value?.stars ? `${note.value.stars} stars` : null].filter(Boolean).join(' ');
        const spans = note.whole
          ? `the whole ${note.scope === 'cut' ? 'cut' : 'recording'}`
          : (note.spans ?? []).map((span) => `${clock(span[0] ?? 0)} – ${span[1] == null ? 'the end' : clock(span[1])}`).join(', ');
        const about = [
          (scopes[note.scope] ?? note.scope) + (note.scope !== 'cut' && note.file ? `: ${note.file}` : ''),
          what,
          spans,
          note.decision ? `about the ${note.decision}` : null,
          note.scope !== 'cut' && note.conv ? `said of ${note.conv}` : null,
          note.by.replace(/^person:/, ''),
        ];
        return (
          <li key={`${note.scope}-${note.id}`} className="flex items-start gap-2 py-2 text-sm">
            <Badge variant={note.sign === 1 ? 'success' : note.sign === -1 ? 'error' : 'secondary'} size="sm" className="mt-0.5 shrink-0">
              {note.sign === 1 ? 'up' : note.sign === -1 ? 'down' : 'note'}
            </Badge>
            <div className="min-w-0 flex-1">
              <div className="break-words">{text || <span className="text-muted-foreground">(no comment)</span>}</div>
              <div className="text-xs break-words text-muted-foreground">{about.filter(Boolean).join(' · ')}</div>
            </div>
            <Tip text="Take this note back">
              <Button variant="ghost" size="icon-xs" aria-label="Take this note back" onClick={() => onTakeBack(note)}>
                <Undo2 />
              </Button>
            </Tip>
          </li>
        );
      })}
    </ul>
  );
}
