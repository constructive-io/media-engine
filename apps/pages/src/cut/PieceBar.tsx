import { Button } from '@constructive-io/ui/button';
import { useDrag } from '@use-gesture/react';
import { DiamondPlus } from 'lucide-react';
import { forwardRef, useImperativeHandle, useRef, useState } from 'react';

import { Hud } from '../shared/Hud';
import { Tip } from '../shared/Tip';
import { cn } from '../shared/cn';
import { short } from '../shared/time';
import type { Key, Piece } from './types';

export type PieceBarHandle = {
  /** Put the playhead `into` seconds into the piece. */
  head(into: number): void;
};

/** The word a key stands before, as the captions show it. */
export const wordOf = (piece: Piece, key: Key): string => piece.text?.words.find((word) => word.word >= key.word && word.count > 0)?.shown || piece.text?.words.find((word) => word.word >= key.word && word.count > 0)?.said || 'the end';

/**
 * One piece from its start to its end: its words where they are said, the playhead, and the places where its
 * framing changes. Pressed or dragged, it goes to that moment. A mark is dragged from word to word, since a key
 * falls when its word is said, and pressed to set it on the picture.
 */
export const PieceBar = forwardRef<
  PieceBarHandle,
  {
    piece: Piece;
    /** The key being framed, by its number among the line's keys. */
    chosen: number | null;
    onSeek(into: number): void;
    onKey(n: number | null): void;
    onKeyMove(n: number, word: number): void;
    onKeyAdd(): void;
  }
>(function PieceBar({ piece, chosen, onSeek, onKey, onKeyMove, onKeyAdd }, ref) {
  const track = useRef<HTMLDivElement>(null);
  const head = useRef<HTMLDivElement>(null);
  const [dragging, setDragging] = useState<{ n: number; at: number; word: number; said: string } | null>(null);
  const length = Math.max(piece.plays_to - piece.a, 0.05);
  const text = piece.text;
  const words = (text?.words ?? []).filter((word) => word.at != null && word.count > 0 && word.at >= -0.001 && word.at < length);
  const keys = text?.keys ?? [];
  // Where a key may fall: as each word is said, and at the line's end.
  const stops = [...words.map((word) => ({ at: word.at!, word: word.word, said: word.shown || word.said })), { at: Math.min(piece.b - piece.a, length), word: words.length ? words[words.length - 1].word + words[words.length - 1].count : 0, said: 'the end' }];

  useImperativeHandle(ref, () => ({
    head(into) {
      if (head.current) head.current.style.left = `${Math.min(Math.max(into / length, 0), 1) * 100}%`;
    },
  }));

  const scrub = useDrag(
    ({ xy: [x], first, event }) => {
      if (first) event.preventDefault();
      const box = track.current!.getBoundingClientRect();
      onSeek(Math.min(Math.max((x - box.left) / box.width, 0), 1) * Math.max(length - 0.04, 0));
    },
    { pointer: { keys: false } },
  );
  const move = useDrag(
    ({ args: [n], movement: [dx], tap, last, event }) => {
      event.stopPropagation();
      const key = keys[n as number];
      if (tap) return onKey(chosen === key.n ? null : key.n);
      const wide = track.current!.getBoundingClientRect().width;
      const want = key.at + (dx / wide) * length;
      const to = stops.reduce((best, stop) => (Math.abs(stop.at - want) < Math.abs(best.at - want) ? stop : best), stops[0]);
      if (last) {
        setDragging(null);
        if (to.word !== key.word) onKeyMove(key.n, to.word);
        return;
      }
      setDragging({ n: key.n, at: to.at, word: to.word, said: to.said });
    },
    { filterTaps: true, pointer: { keys: false } },
  );

  return (
    <div className="flex shrink-0 items-center gap-2" data-slot="piece-bar">
      <div ref={track} {...scrub()} role="slider" aria-label={`Where the player is in ${piece.who}'s piece`} aria-valuemin={0} aria-valuemax={Math.round(length * 10) / 10} aria-valuenow={0} tabIndex={-1} className="relative h-9 min-w-0 flex-1 cursor-pointer touch-none rounded-md border bg-muted/40 select-none" data-slot="piece-track">
        <div className="pointer-events-none absolute inset-0 overflow-hidden rounded-md">
        {words.map((word, n) => {
          const until = n + 1 < words.length ? words[n + 1].at! : length;
          return (
            <span
              key={`${word.word}-${n}`}
              className={cn('pointer-events-none absolute bottom-0.5 truncate border-l border-border ps-1 text-[11px] leading-4 text-muted-foreground', !word.shown && 'line-through opacity-60')}
              style={{ left: `${(word.at! / length) * 100}%`, width: `${((until - word.at!) / length) * 100}%` }}
            >
              {word.shown || word.said}
            </span>
          );
        })}
        <div ref={head} className="absolute inset-y-0 z-10 w-0.5 bg-destructive" style={{ left: 0 }} />
        <span className="tabular absolute top-0.5 right-1.5 text-[10px] leading-4 text-muted-foreground/80">{short(length)}</span>
        </div>
        {keys.map((key, n) => {
          const mine = dragging?.n === key.n ? dragging : null;
          const bound = move(n);
          return (
            <div
              key={key.n}
              {...bound}
              onPointerDown={(event) => {
                event.stopPropagation();
                bound.onPointerDown?.(event);
              }}
              role="button"
              tabIndex={0}
              aria-label={`The framing changes at “${wordOf(piece, key)}”`}
              aria-pressed={chosen === key.n}
              data-key={key.n}
              data-chosen={chosen === key.n ? '' : undefined}
              onKeyDown={(event) => {
                if (event.key === 'Enter' || event.key === ' ') {
                  event.preventDefault();
                  event.stopPropagation();
                  onKey(chosen === key.n ? null : key.n);
                }
              }}
              className="group absolute top-0 z-20 flex h-5 w-5 -translate-x-1/2 cursor-grab touch-none items-center justify-center outline-none active:cursor-grabbing"
              style={{ left: `${(Math.min(mine ? mine.at : key.at, length) / length) * 100}%` }}
            >
              <span className={cn('size-2.5 rotate-45 rounded-[2px] border border-background bg-primary shadow-sm transition-transform group-hover:scale-125 group-focus-visible:ring-2 group-focus-visible:ring-ring', chosen === key.n && 'scale-125 ring-2 ring-primary/40')} />
              {mine && <Hud className="bottom-full left-1/2 mb-1 -translate-x-1/2">at “{mine.said}”</Hud>}
            </div>
          );
        })}
      </div>
      {text && !text.why_not && (
        <Tip text="Change the framing from the word said here: a push-in, set on the picture" keys="K">
          <Button variant="outline" size="icon-sm" aria-label="Change the framing from the word said here" onClick={onKeyAdd} data-slot="key-add">
            <DiamondPlus />
          </Button>
        </Tip>
      )}
    </div>
  );
});
