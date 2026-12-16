import { Popover, PopoverContent, PopoverTrigger } from '@constructive-io/ui/popover';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@constructive-io/ui/select';
import { Switch } from '@constructive-io/ui/switch';
import { useState } from 'react';

import { cn } from '../shared/cn';
import { Dial } from './Dial';
import type { Join, Piece } from './types';

/** What each join is called on the page. */
const NAMES: Record<string, string> = {
  cut: 'A cut',
  dissolve: 'A dissolve',
  fade: 'A fade',
  dip: 'A dip to',
  whip: 'A whip',
  slide: 'A slide',
  wipe: 'A wipe',
  zoom: 'A zoom through',
  circle: 'A circle that',
  radial: 'A sweep round',
  blur: 'A blur',
  pixelize: 'Into blocks and out',
};
const WAYS: Record<string, string> = { black: 'black', white: 'white', left: 'to the left', right: 'to the right', up: 'upward', down: 'downward', open: 'opens', close: 'closes' };

const called = (kind: string, way?: string | null): string => (way ? `${NAMES[kind] ?? kind} ${WAYS[way] ?? way}` : (NAMES[kind] ?? kind));

/** How a join reads in a line: "a dissolve, 0.4 s". */
export const joinSaid = (join: Join | null): string =>
  !join ? 'Nothing written: it follows as recorded' : [called(join.kind, join.way), join.for ? `${join.for} s` : null, join.lead ? `sound ${join.lead} s early` : null, join.trail ? `sound ${join.trail} s late` : null].filter(Boolean).join(', ');

export type JoinAsked = { kind?: string | null; way?: string; for?: number; lead?: number; trail?: number; settle?: boolean };

/**
 * How a piece follows the one before it: the mark between them in the strip, pressed. A cut, a join of the
 * format's, or nothing written; how long it takes; the sound let in early or left on late.
 */
export function JoinPop({ piece, joins, onJoin }: { piece: Piece; joins: Record<string, string[]>; onJoin(asked: JoinAsked): void }) {
  const [open, setOpen] = useState(false);
  const join = piece.join;
  const value = !join ? 'none' : join.way ? `${join.kind}:${join.way}` : join.kind;
  const options = Object.entries(joins).flatMap(([kind, ways]) => (ways.length ? ways.map((way) => [`${kind}:${way}`, called(kind, way)]) : [[kind, called(kind)]]));
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger
        render={
          <button
            type="button"
            aria-label={`How this piece follows the one before it: ${joinSaid(join)}`}
            title={joinSaid(join)}
            data-slot="join"
            data-join={join ? join.kind : 'none'}
            className="group/join relative z-10 -mx-1 flex w-3 shrink-0 cursor-pointer items-center justify-center self-stretch rounded outline-none hover:bg-primary/15 focus-visible:ring-2 focus-visible:ring-ring aria-expanded:bg-primary/15"
          />
        }
      >
        <span className={cn('rounded-full transition-all', !join ? 'size-1 bg-muted-foreground/40 group-hover/join:size-1.5' : join.kind === 'cut' ? 'h-full w-0.5 bg-muted-foreground/60' : 'h-full w-1 bg-primary')} />
      </PopoverTrigger>
      <PopoverContent align="center" side="top" className="flex w-80 flex-col gap-3 p-3" data-slot="join-popover">
        <div className="text-xs font-medium text-muted-foreground">How it follows the piece before it</div>
        <Select value={value} onValueChange={(next) => onJoin(next === 'none' ? { kind: null } : { kind: (next as string).split(':')[0], way: (next as string).split(':')[1] })}>
          <SelectTrigger size="sm" aria-label="The join" data-slot="join-kind">
            <SelectValue>{(chosen: string) => (chosen === 'none' ? 'As recorded: nothing written' : called(chosen.split(':')[0], chosen.split(':')[1]))}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="none">As recorded: nothing written</SelectItem>
            {options.map(([id, said]) => (
              <SelectItem key={id} value={id}>
                {said}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        {!join && <p className="text-xs text-muted-foreground">Two pieces that follow each other in one recording then play through the pause between them. A cut takes the pause out.</p>}
        {join && join.kind !== 'cut' && <Dial label="It takes" unit=" s" min={0.1} max={2} step={0.05} value={join.for ?? 0.5} slot="join-for" onSet={(value) => onJoin({ for: value })} />}
        {join && (
          <>
            <Dial label="Sound early" unit=" s" min={0} max={2} step={0.05} value={join.lead ?? 0} slot="join-lead" onSet={(value) => onJoin({ lead: value })} />
            <Dial label="Sound late" unit=" s" min={0} max={2} step={0.05} value={join.trail ?? 0} slot="join-trail" onSet={(value) => onJoin({ trail: value })} />
            <p className="text-xs text-muted-foreground">Early, this piece is heard before it is seen. Late, the piece before it is heard on over this one.</p>
            <label className="flex items-start gap-2.5 text-sm">
              <Switch checked={!!join.settle} onCheckedChange={(checked) => onJoin({ settle: checked })} className="mt-0.5" data-slot="join-settle" />
              <span>
                Hold its first frame until the picture settles
                <span className="block text-xs text-muted-foreground">For a slide that fades in as the line starts.</span>
              </span>
            </label>
          </>
        )}
      </PopoverContent>
    </Popover>
  );
}
