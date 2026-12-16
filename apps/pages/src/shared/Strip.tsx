import { useDrag } from '@use-gesture/react';
import { X } from 'lucide-react';
import { type ReactNode, forwardRef, useImperativeHandle, useRef, useState } from 'react';

import { Hud } from './Hud';
import { cn } from './cn';

/** One piece of a strip: how long it plays, and what to write on it. */
export type StripPiece = {
  id: number;
  length: number;
  title: string;
  text: string;
  /** Drawn hatched: it cannot be played here. */
  missing?: boolean;
  /** A join written before it: a hard cut, or something softer (a dissolve). */
  join?: 'cut' | 'soft' | null;
  /** A word shown on it for a moment (`saved`). */
  flag?: string | null;
  /** Small marks under its title (notes on it). */
  marks?: ReactNode;
};

export type StripHandle = {
  /** Put the playhead on a piece, a share of the way through it; null takes it away. */
  head(id: number | null, share?: number): void;
};

type Props = {
  pieces: StripPiece[];
  selected: number | null;
  onSelect(id: number): void;
  /** An edge dragged by `by` seconds: called as it moves, and with `done` when let go. What it returns is
   * shown beside the edge while it moves. */
  onTrim?(id: number, edge: 'start' | 'end', by: number, done: boolean): string | void;
  /** A piece dragged to another place, counted from 0. */
  onMove?(id: number, to: number): void;
  onRemove?(id: number): void;
  /** What stands between a piece and the one before it, in place of the plain mark: something to press. */
  between?(id: number): ReactNode;
};

type Dragging =
  | { kind: 'move'; id: number; dx: number; to: number; at: number }
  | { kind: 'trim'; id: number; edge: 'start' | 'end'; dx: number; said: string };

/**
 * Pieces in a row, to scale, changed by hand: an edge dragged to trim, a piece dragged along the row to
 * move it, a small cross to take it out. The page says what each of those does to what it shows.
 */
export const Strip = forwardRef<StripHandle, Props>(function Strip({ pieces, selected, onSelect, onTrim, onMove, onRemove, between }, ref) {
  const row = useRef<HTMLDivElement>(null);
  const head = useRef<HTMLDivElement>(null);
  const boxes = useRef(new Map<number, HTMLDivElement>());
  const [dragging, setDragging] = useState<Dragging | null>(null);
  const total = pieces.reduce((sum, piece) => sum + Math.max(piece.length, 0.05), 0);

  useImperativeHandle(ref, () => ({
    head(id, share = 0) {
      const box = id == null ? null : boxes.current.get(id);
      if (!head.current) return;
      head.current.style.display = box ? 'block' : 'none';
      if (box) head.current.style.left = `${box.offsetLeft + box.offsetWidth * Math.min(Math.max(share, 0), 1)}px`;
    },
  }));

  /** Seconds for each pixel of the row, as it is drawn now. */
  const perPixel = () => {
    const width = [...boxes.current.values()].reduce((sum, box) => sum + box.offsetWidth, 0);
    return width > 0 ? total / width : 0;
  };

  const move = useDrag(
    ({ args: [id], movement: [dx], xy: [x], tap, last, first, event }) => {
      if (tap) return onSelect(id as number);
      if (!onMove) return;
      if (first) event.preventDefault();
      // Where it would land: after every other piece whose middle the pointer has passed.
      const others = pieces.filter((piece) => piece.id !== id);
      let to = 0;
      let at = row.current!.getBoundingClientRect().left;
      for (const other of others) {
        const box = boxes.current.get(other.id)!.getBoundingClientRect();
        if (x > box.left + box.width / 2) {
          to += 1;
          at = box.right;
        } else break;
      }
      if (to === 0 && others.length) at = boxes.current.get(others[0].id)!.getBoundingClientRect().left;
      if (last) {
        setDragging(null);
        if (to !== pieces.findIndex((piece) => piece.id === id)) onMove(id as number, to);
        return;
      }
      setDragging({ kind: 'move', id: id as number, dx, to, at: at - row.current!.getBoundingClientRect().left });
    },
    { filterTaps: true, threshold: 6, axis: 'x', pointer: { keys: false } },
  );

  const scale = useRef(0);
  const trim = useDrag(
    ({ args: [id, edge], movement: [dx], first, last, event }) => {
      if (first) scale.current = perPixel();
      const told = onTrim?.(id as number, edge as 'start' | 'end', dx * scale.current, last);
      setDragging(last ? null : { kind: 'trim', id: id as number, edge: edge as 'start' | 'end', dx, said: told || '' });
    },
    { axis: 'x', pointer: { keys: false } },
  );

  return (
    <div ref={row} className="relative flex h-[52px] touch-none gap-1" data-slot="strip">
      {pieces.map((piece, place) => {
        const mine = dragging?.id === piece.id ? dragging : null;
        const edge = (which: 'start' | 'end') => {
          if (!onTrim) return null;
          const bound = trim(piece.id, which);
          const moving = mine?.kind === 'trim' && mine.edge === which;
          return (
            <div
              {...bound}
              data-edge={which}
              title={which === 'start' ? 'Drag to change where it starts' : 'Drag to change where it ends'}
              className={cn(
                'absolute inset-y-0 z-10 w-2.5 cursor-ew-resize touch-none opacity-0 group-hover:opacity-100 group-data-[selected]:opacity-100',
                which === 'start' ? 'left-0' : 'right-0',
                moving && 'opacity-100',
              )}
              style={moving ? { transform: `translateX(${mine.dx}px)` } : undefined}
            >
              <div className={cn('absolute inset-y-1 w-1 rounded-full bg-primary', which === 'start' ? 'left-0.5' : 'right-0.5')} />
              {moving && mine.said && <Hud className={cn('bottom-full mb-2', which === 'start' ? 'left-0' : 'right-0')}>{mine.said}</Hud>}
            </div>
          );
        };
        return (
          <div key={piece.id} className="contents">
            {between && place > 0 ? between(piece.id) : piece.join && <div className={cn('w-0.5 shrink-0 self-stretch rounded-full', piece.join === 'cut' ? 'bg-muted-foreground/60' : 'bg-primary')} />}
            {/* The piece, and on it what is pressed apart from it: its edges and its cross are beside the part that is dragged,
                not inside it, so pressing one never starts a move. However short it is, it is wide enough to have a
                middle to move it by between its two edges. */}
            <div
              ref={(element) => {
                if (element) boxes.current.set(piece.id, element);
                else boxes.current.delete(piece.id);
              }}
              data-piece={piece.id}
              data-selected={piece.id === selected ? '' : undefined}
              className={cn('group relative min-w-9', mine?.kind === 'move' && 'z-10 opacity-80')}
              style={{ flex: `${Math.max(piece.length, 0.05)} 1 0`, transform: mine?.kind === 'move' ? `translateX(${mine.dx}px)` : undefined }}
            >
              <div
                {...move(piece.id)}
                role="button"
                tabIndex={0}
                aria-pressed={piece.id === selected}
                aria-label={`${piece.title}: ${piece.text}`}
                onKeyDown={(event) => {
                  if (event.key === 'Enter') {
                    event.preventDefault();
                    onSelect(piece.id);
                  }
                }}
                className={cn(
                  'h-full cursor-pointer touch-none overflow-hidden rounded-md border bg-muted/60 px-2 py-1.5 text-left outline-none transition-colors',
                  'hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring',
                  'group-data-[selected]:border-primary group-data-[selected]:bg-primary/10 group-data-[selected]:ring-1 group-data-[selected]:ring-primary',
                  piece.missing && 'bg-[repeating-linear-gradient(45deg,transparent_0_6px,var(--border)_6px_12px)]',
                  mine?.kind === 'move' && 'shadow-lg',
                )}
              >
                <div className="flex items-center gap-1.5 text-xs font-semibold whitespace-nowrap">
                  {piece.title}
                  {piece.marks}
                  {piece.flag && <span className="font-normal text-primary">{piece.flag}</span>}
                </div>
                <div className="truncate text-xs text-muted-foreground">{piece.text}</div>
              </div>
              {edge('start')}
              {edge('end')}
              {onRemove && (
                <button
                  type="button"
                  aria-label={`Drop ${piece.title}: ${piece.text}`}
                  title="Drop this piece (Delete). It can be brought back"
                  onClick={() => onRemove(piece.id)}
                  className="absolute -top-2 -right-2 z-20 hidden size-5 items-center justify-center rounded-full border bg-background text-muted-foreground shadow-sm group-hover:flex hover:text-destructive focus-visible:flex"
                >
                  <X className="size-3" />
                </button>
              )}
            </div>
          </div>
        );
      })}
      {dragging?.kind === 'move' && <div className="pointer-events-none absolute inset-y-0 z-20 w-0.5 rounded-full bg-primary" style={{ left: dragging.at - 1 }} />}
      <div ref={head} className="pointer-events-none absolute -inset-y-1 z-10 hidden w-0.5 rounded-full bg-destructive" />
    </div>
  );
});
