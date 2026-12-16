import { Button } from '@constructive-io/ui/button';
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@constructive-io/ui/collapsible';
import { Input } from '@constructive-io/ui/input';
import { Popover, PopoverContent, PopoverTrigger } from '@constructive-io/ui/popover';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@constructive-io/ui/select';
import { ArrowLeft, ArrowRight, ChevronRight, Copy, IdCard, Play, Scissors, SkipForward, Trash2, X } from 'lucide-react';
import { useEffect, useState } from 'react';

import { Tip } from '../shared/Tip';
import { NotesBar, NotesList, type NoteAsked, type NoteTold } from '../shared/notes';
import { clock, seconds, signed } from '../shared/time';
import { say } from '../shared/toasts';
import { Dial } from './Dial';
import { Words } from './Words';
import type { Cut, Framing, Piece } from './types';

/** A line's own colour: the short's grade, none of it, or footage shot flat brought back. */
const GRADES: Record<string, string> = { short: 'As the short’s', off: 'Left as shot', log: 'Shot flat (log)' };
const PLACES: Record<string, string> = { usual: 'Where cards go', upper: 'Upper', middle: 'Middle', lower: 'Lower' };
const CAPTIONS: Record<string, string> = { pop: 'Pop', lines: 'Lines', card: 'Card', chip: 'Chip', off: 'None' };

export type NameAsked = { title?: string; subtitle?: string; for?: number; at?: string | null; remove?: true };

/** The name card shown as a piece starts: who is talking, and who they are. */
function NameCard({ piece, onName }: { piece: Piece; onName(asked: NameAsked): void }) {
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState('');
  const [subtitle, setSubtitle] = useState('');
  const [seconds, setSeconds] = useState(3);
  const [at, setAt] = useState('usual');
  useEffect(() => {
    setTitle(piece.name?.title ?? '');
    setSubtitle(piece.name?.subtitle ?? '');
    setSeconds(piece.name?.for ?? 3);
    setAt(typeof piece.name?.at === 'string' ? piece.name.at : 'usual');
  }, [piece.name, open]);
  const save = () => {
    if (!title.trim()) return void say.info({ message: 'A name card says a name' });
    setOpen(false);
    if (title.trim() !== (piece.name?.title ?? '') || subtitle.trim() !== (piece.name?.subtitle ?? '') || seconds !== (piece.name?.for ?? 3) || at !== (piece.name?.at ?? 'usual') || !piece.name)
      onName({ title: title.trim(), subtitle: subtitle.trim(), for: seconds, ...(at !== (piece.name?.at ?? 'usual') ? { at: at === 'usual' ? null : at } : {}) });
  };
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button variant="outline" size="sm" className="min-w-0 justify-start" data-slot="name-card">
          <IdCard />
          <span className="truncate">{piece.name ? piece.name.title : 'Name card'}</span>
        </Button>
      </PopoverTrigger>
      <PopoverContent align="start" className="flex w-80 flex-col gap-2.5 p-3" data-slot="name-popover">
        <div className="text-xs font-medium text-muted-foreground">A name card, shown as this piece starts</div>
        <Input size="sm" autoFocus aria-label="The name" placeholder="Jo Example" value={title} onChange={(event) => setTitle(event.target.value)} onKeyDown={(event) => event.key === 'Enter' && save()} data-slot="name-title" />
        <Input size="sm" aria-label="Who they are" placeholder="Host, Example Studio" value={subtitle} onChange={(event) => setSubtitle(event.target.value)} onKeyDown={(event) => event.key === 'Enter' && save()} data-slot="name-subtitle" />
        <Dial label="It shows for" unit=" s" min={1} max={8} step={0.5} value={seconds} onSet={setSeconds} />
        <label className="flex items-center gap-3 text-sm">
          <span className="w-24 shrink-0">It sits</span>
          <Select value={at} onValueChange={(value) => setAt(value as string)}>
            <SelectTrigger size="sm" className="min-w-0 flex-1" aria-label="Where the name card sits" data-slot="name-at">
              <SelectValue>{(value: string) => PLACES[value] ?? value}</SelectValue>
            </SelectTrigger>
            <SelectContent>
              {Object.entries(PLACES).map(([value, said]) => (
                <SelectItem key={value} value={value}>
                  {said}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </label>
        <div className="flex items-center gap-1.5">
          <Button size="xs" onClick={save} data-slot="name-save">
            {piece.name ? 'Save' : 'Add it'}
          </Button>
          <span className="grow" />
          {piece.name && (
            <Button
              size="xs"
              variant="ghost"
              className="text-muted-foreground hover:text-destructive"
              onClick={() => {
                setOpen(false);
                onName({ remove: true });
              }}
              data-slot="name-remove"
            >
              <Trash2 />
              Take it away
            </Button>
          )}
        </div>
      </PopoverContent>
    </Popover>
  );
}

// Whether the numbers are open is remembered from piece to piece: someone who works in numbers keeps them.
let fineOpen = false;

/**
 * A field that is written when it is left, or on Enter; what cannot be read is said and put back. Once the engine
 * has answered, the field says what is true: the value taken, or, when it was refused, the value it still has.
 */
function Field({ label, value, onSet, parse, wide }: { label: string; value: string; onSet(value: number): Promise<unknown> | void; parse(typed: string): number; wide?: boolean }) {
  const [typed, setTyped] = useState(value);
  const [answered, setAnswered] = useState(0);
  useEffect(() => setTyped(value), [value, answered]);
  return (
    <Input
      aria-label={label}
      title={label}
      size="sm"
      className={`tabular ${wide ? 'w-24' : 'w-16'} shrink-0 text-center`}
      value={typed}
      onChange={(event) => setTyped(event.target.value)}
      onKeyDown={(event) => {
        if (event.key === 'Enter') (event.target as HTMLElement).blur();
      }}
      onBlur={() => {
        if (typed.trim() === value) return;
        const told = parse(typed);
        if (Number.isNaN(told)) {
          say.info({ message: `${label}: that is not a number this takes` });
          setTyped(value);
        } else void Promise.resolve(onSet(told)).finally(() => setAnswered((count) => count + 1));
      }}
    />
  );
}

/**
 * The piece chosen: what it is, a bar to say why, and, folded away, the same changes the strip and the
 * window make by hand, in numbers.
 */
export function Selected({
  cut,
  piece,
  place,
  end,
  chosenKey,
  about,
  stretch,
  scopes,
  onSeek,
  onShow,
  onKey,
  onSplit,
  onDuplicate,
  onSays,
  onName,
  onPlay,
  onTrim,
  onHere,
  onMove,
  onDrop,
  onFrame,
  onMark,
  onKeep,
  onTakeBack,
  onClose,
}: {
  cut: Cut;
  piece: Piece;
  /** Its place among the pieces that play, and how many there are. */
  place: [number, number];
  end: boolean;
  /** The key at a word that is being framed. */
  chosenKey: number | null;
  about: string;
  stretch: { said: string; marked: boolean };
  scopes: Record<string, string>;
  onSeek(into: number): void;
  onShow(first: number, last: number, shown: string): Promise<unknown>;
  onKey(n: number | null): void;
  onSplit(): void;
  onDuplicate(): void;
  onSays(asked: { who?: string; caption?: string | null; grade?: string | null }): void;
  onName(asked: NameAsked): void;
  onPlay(tail: boolean): void;
  onTrim(change: { a?: number; b?: number }): Promise<unknown> | void;
  /** Where the player is in this piece, in its recording's time; null when it is elsewhere. */
  onHere(): number | null;
  onMove(by: -1 | 1): void;
  onDrop(): void;
  onFrame(asked: Framing): Promise<unknown>;
  onMark(which: 'in' | 'out' | 'clear'): void;
  onKeep(note: NoteAsked): Promise<boolean>;
  onTakeBack(note: NoteTold): void;
  onClose(): void;
}) {
  const [fine, setFine] = useState(fineOpen);
  const frame = piece.frame;
  const numbered = !!frame?.boxes && frame.follow === 'centre' && !frame.timed;
  const which = end && frame?.ends ? 1 : 0;

  const edge = (isEnd: boolean) => {
    const value = isEnd ? piece.b : piece.a;
    const set = (t: number) => onTrim(isEnd ? { b: Math.max(0, Math.round(t * 1000) / 1000) } : { a: Math.max(0, Math.round(t * 1000) / 1000) });
    return (
      <div className="flex items-center gap-1">
        <span className="w-14 shrink-0 text-xs text-muted-foreground">{isEnd ? 'End' : 'Start'}</span>
        {[-0.1].map((by) => (
          <Button key={by} variant="outline" size="xs" onClick={() => set(value + by)} aria-label={`${isEnd ? 'End' : 'Start'} ${-by} s earlier`}>
            {signed(by, 1)}
          </Button>
        ))}
        <Field label={isEnd ? 'Where it ends' : 'Where it starts'} value={clock(value)} parse={seconds} onSet={set} wide />
        {[0.1].map((by) => (
          <Button key={by} variant="outline" size="xs" onClick={() => set(value + by)} aria-label={`${isEnd ? 'End' : 'Start'} ${by} s later`}>
            +{by}
          </Button>
        ))}
        <Tip text={`${isEnd ? 'End' : 'Start'} it where the player is now`}>
          <Button
            variant="ghost"
            size="xs"
            onClick={() => {
              const here = onHere();
              if (here == null) say.info({ message: 'Play or stop inside this piece first' });
              else set(here);
            }}
          >
            Here
          </Button>
        </Tip>
      </div>
    );
  };

  return (
    <aside data-slot="selected" aria-label="The piece chosen" className="flex max-w-full shrink-0 flex-col overflow-hidden rounded-lg border bg-card text-card-foreground lg:w-[22rem]">
      <div className="flex items-center gap-2 border-b py-2 ps-4 pe-2">
        <div className="flex min-w-0 flex-1">
          <Select value={piece.who} onValueChange={(value) => value !== piece.who && onSays({ who: value as string })}>
            <SelectTrigger size="sm" className="-ms-2 h-7 w-auto max-w-full min-w-0 gap-1 border-transparent bg-transparent px-2 text-sm font-semibold shadow-none hover:bg-muted" aria-label="Who says it" data-slot="who">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {cut.speakers.map((one) => (
                <SelectItem key={one} value={one}>
                  {one}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <span className="tabular shrink-0 text-xs text-muted-foreground">
          {clock(piece.a)} – {clock(piece.b)} · {(piece.b - piece.a).toFixed(2)} s
        </span>
        <Tip text="Let go of the piece" keys="Esc">
          <Button variant="ghost" size="icon-xs" aria-label="Let go of the piece" onClick={onClose} data-slot="selected-close">
            <X />
          </Button>
        </Tip>
      </div>
      <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-4">
        <div className="flex flex-col gap-1.5">
          <Words piece={piece} chosen={chosenKey} onSeek={onSeek} onShow={onShow} onKey={onKey} />
          <p className="text-xs break-words text-muted-foreground">
            {piece.shown ?? piece.source ?? 'no recording'}
            {piece.camera && piece.camera !== 'auto' ? `, camera ${piece.camera}` : ''} · line {piece.line}
            {piece.why_not ? ` · ${piece.why_not}` : ''}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" onClick={() => onPlay(false)} data-slot="play-piece">
            <Play />
            Play it
          </Button>
          <Tip text="Play its last two seconds">
            <Button variant="outline" size="icon-sm" aria-label="Play its last two seconds" onClick={() => onPlay(true)}>
              <SkipForward />
            </Button>
          </Tip>
          <Tip text="Split it in two where the player is" keys="S">
            <Button variant="outline" size="icon-sm" aria-label="Split it in two where the player is" onClick={onSplit} data-slot="split-piece">
              <Scissors />
            </Button>
          </Tip>
          <Tip text="Write it again after itself">
            <Button variant="outline" size="icon-sm" aria-label="Write it again after itself" onClick={onDuplicate} data-slot="duplicate-piece">
              <Copy />
            </Button>
          </Tip>
          <span className="grow" />
          <Tip text="Drop this piece. It stays in the script as a comment, and can be brought back" keys="Delete">
            <Button variant="ghost" size="sm" onClick={onDrop} className="text-muted-foreground hover:text-destructive" data-slot="drop-piece">
              <Trash2 />
              Drop
            </Button>
          </Tip>
        </div>
        <div className="flex flex-wrap items-center gap-2 border-t pt-4">
          <Select value={piece.says.caption ?? 'short'} onValueChange={(value) => onSays({ caption: value === 'short' ? null : (value as string) })}>
            <SelectTrigger size="sm" className="w-auto min-w-0 gap-1.5" aria-label="This piece's captions" data-slot="caption-here">
              <SelectValue>{(value: string) => (value === 'short' ? `Captions: as the short’s` : `Captions: ${CAPTIONS[value]?.toLowerCase() ?? value}`)}</SelectValue>
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="short">As the short’s ({(CAPTIONS[cut.look.captions.style] ?? cut.look.captions.style).toLowerCase()})</SelectItem>
              {Object.entries(CAPTIONS).map(([value, said]) => (
                <SelectItem key={value} value={value}>
                  {said}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Select value={piece.says.grade ?? 'short'} onValueChange={(value) => onSays({ grade: value === 'short' ? null : (value as string) })}>
            <SelectTrigger size="sm" className="w-auto min-w-0 gap-1.5" aria-label="This piece's colour" data-slot="grade-here">
              <SelectValue>{(value: string) => `Colour: ${GRADES[value]?.toLowerCase() ?? value}`}</SelectValue>
            </SelectTrigger>
            <SelectContent>
              {Object.entries(GRADES).map(([value, said]) => (
                <SelectItem key={value} value={value}>
                  {said}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <NameCard piece={piece} onName={onName} />
        </div>
        <div className="flex flex-col gap-2 border-t pt-4">
          <NotesBar
            scopes={[
              { id: 'cut', label: 'This cut only', help: `Kept beside the script, in ${cut.notes_file}. It is about this cut and goes no further.` },
              {
                id: 'footage',
                label: 'This footage, always',
                help: 'Written on the recording itself, over the stretch this piece uses. Every later cut from this footage reads it.',
                whole: 'Turn the whole recording down, not only this stretch',
              },
            ]}
            abouts={cut.decisions}
            about={about}
            stretch={stretch}
            onMark={onMark}
            onKeep={onKeep}
          />
          <NotesList notes={piece.notes} scopes={scopes} onTakeBack={onTakeBack} />
        </div>
        <Collapsible
          open={fine}
          onOpenChange={(open) => {
            fineOpen = open;
            setFine(open);
          }}
          className="border-t pt-3"
        >
          <CollapsibleTrigger className="flex w-fit items-center justify-start gap-1 text-sm text-muted-foreground hover:text-foreground" data-slot="fine-toggle">
            <ChevronRight className={`size-4 transition-transform ${fine ? 'rotate-90' : ''}`} />
            Fine tune
          </CollapsibleTrigger>
          <CollapsibleContent>
            <div className="mt-3 flex flex-col gap-2" data-slot="fine">
              {edge(false)}
              {edge(true)}
              {numbered && frame && (
                <div className="flex items-center gap-1">
                  <span className="w-14 shrink-0 text-xs text-muted-foreground">Window</span>
                  <Field label={`Zoom, ${cut.zooms[0]} to ${cut.zooms[1]}`} value={signed(frame.zoom![which], 3)} parse={(typed) => Number(typed.replace('−', '-'))} onSet={(zoom) => onFrame({ zoom, end })} />
                  <span className="text-xs text-muted-foreground">×</span>
                  <Field label="Across, -1 (left) to 1 (right)" value={signed(frame.x![which], 3)} parse={(typed) => Number(typed.replace('−', '-'))} onSet={(x) => onFrame({ x, end })} />
                  <Field label="Down, -1 (top) to 1 (bottom)" value={signed(frame.y![which], 3)} parse={(typed) => Number(typed.replace('−', '-'))} onSet={(y) => onFrame({ y, end })} />
                  {frame.pan && <span className="text-xs text-muted-foreground">{end ? 'end' : 'start'}</span>}
                </div>
              )}
              <div className="flex items-center gap-1">
                <span className="w-14 shrink-0 text-xs text-muted-foreground">Place</span>
                <Button variant="outline" size="xs" disabled={place[0] <= 0} onClick={() => onMove(-1)}>
                  <ArrowLeft />
                  Earlier
                </Button>
                <Button variant="outline" size="xs" disabled={place[0] < 0 || place[0] >= place[1] - 1} onClick={() => onMove(1)}>
                  Later
                  <ArrowRight />
                </Button>
                <span className="text-xs text-muted-foreground">
                  {place[0] + 1} of {place[1]}
                </span>
              </div>
            </div>
          </CollapsibleContent>
        </Collapsible>
      </div>
    </aside>
  );
}
