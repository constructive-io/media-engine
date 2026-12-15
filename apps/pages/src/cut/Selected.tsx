import { Button } from '@constructive-io/ui/button';
import { Card, CardContent } from '@constructive-io/ui/card';
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@constructive-io/ui/collapsible';
import { Input } from '@constructive-io/ui/input';
import { toast } from '@constructive-io/ui/toast';
import { ArrowLeft, ArrowRight, ChevronRight, Play, SkipForward, Trash2 } from 'lucide-react';
import { useEffect, useState } from 'react';

import { NotesBar, NotesList, type NoteAsked, type NoteTold } from '../shared/notes';
import { clock, seconds, signed } from '../shared/time';
import type { Cut, Framing, Piece } from './types';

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
          toast.info({ message: `${label}: that is not a number this takes` });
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
  about,
  stretch,
  scopes,
  onPlay,
  onTrim,
  onHere,
  onMove,
  onDrop,
  onFrame,
  onMark,
  onKeep,
  onTakeBack,
}: {
  cut: Cut;
  piece: Piece;
  /** Its place among the pieces that play, and how many there are. */
  place: [number, number];
  end: boolean;
  about: string;
  stretch: { said: string; marked: boolean };
  scopes: Record<string, string>;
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
        <Button
          variant="ghost"
          size="xs"
          title="Where the player is now"
          onClick={() => {
            const here = onHere();
            if (here == null) toast.info({ message: 'Play or stop inside this piece first' });
            else set(here);
          }}
        >
          here
        </Button>
      </div>
    );
  };

  return (
    <Card data-slot="selected">
      <CardContent className="flex flex-col gap-4">
        <div className="flex flex-col gap-1">
          <div className="flex items-baseline justify-between gap-2">
            <span className="font-semibold">{piece.who}</span>
            <span className="tabular text-xs text-muted-foreground">
              {clock(piece.a)} – {clock(piece.b)} · {(piece.b - piece.a).toFixed(2)} s
            </span>
          </div>
          <p className="text-sm">{piece.words}</p>
          <p className="text-xs break-words text-muted-foreground">
            {piece.shown ?? piece.source ?? 'no recording'}
            {piece.camera && piece.camera !== 'auto' ? `, camera ${piece.camera}` : ''} · line {piece.line}
            {piece.why_not ? ` · ${piece.why_not}` : ''}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" onClick={() => onPlay(false)}>
            <Play />
            Play it
          </Button>
          <Button variant="outline" size="sm" onClick={() => onPlay(true)} title="Its last two seconds">
            <SkipForward />
            Its end
          </Button>
          <span className="grow" />
          <Button variant="ghost" size="sm" onClick={onDrop} title="Drop this piece (Delete). It can be brought back." className="text-muted-foreground hover:text-destructive">
            <Trash2 />
            Drop
          </Button>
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
      </CardContent>
    </Card>
  );
}
