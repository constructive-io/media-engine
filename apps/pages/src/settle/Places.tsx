import { Check, Flag, TriangleAlert } from 'lucide-react';
import { useEffect, useLayoutEffect, useRef, useState } from 'react';

import { cn } from '../shared/cn';
import type { Item } from './types';

const WIDE = 136;
const GAP = 6;

/**
 * Every disagreement in a row under the one shown, in the order of the document, the one shown kept in the
 * middle: its page, what the two readers read, and whether it is settled. The last place of the row is the
 * end: what was settled, all told. Only the places in sight are drawn.
 */
export function Places({ items, at, onShow }: { items: Item[]; at: number; onShow(at: number): void }) {
  const row = useRef<HTMLDivElement>(null);
  const [sight, setSight] = useState<[number, number]>([0, 0]);
  const places = items.length + 1;

  useLayoutEffect(() => {
    const element = row.current!;
    const read = () => setSight([element.scrollLeft, element.clientWidth]);
    read();
    element.addEventListener('scroll', read, { passive: true });
    const watching = new ResizeObserver(read);
    watching.observe(element);
    return () => {
      element.removeEventListener('scroll', read);
      watching.disconnect();
    };
  }, []);

  useEffect(() => {
    const element = row.current;
    if (!element) return;
    element.scrollLeft = Math.max(0, at * (WIDE + GAP) + WIDE / 2 - element.clientWidth / 2);
  }, [at, places]);

  const first = Math.max(0, Math.floor(sight[0] / (WIDE + GAP)) - 4);
  const last = Math.min(places, Math.ceil((sight[0] + sight[1]) / (WIDE + GAP)) + 4);
  const left = items.filter((item) => item.chosen == null).length;
  const place = 'absolute top-1 flex h-[52px] cursor-pointer flex-col justify-center gap-0.5 rounded-md border px-2.5 text-left outline-none transition-colors hover:bg-accent/50 focus-visible:ring-2 focus-visible:ring-ring';
  const shown = 'border-primary bg-primary/10 ring-1 ring-primary hover:bg-primary/10';
  return (
    <nav ref={row} aria-label="The disagreements" data-slot="places" className="h-[72px] shrink-0 overflow-x-auto overflow-y-hidden border-t pt-1.5">
      <div className="relative h-[60px]" style={{ width: places * (WIDE + GAP) - GAP }}>
        {Array.from({ length: last - first }, (_, k) => first + k).map((n) => {
          const style = { left: n * (WIDE + GAP), width: WIDE };
          if (n === items.length)
            return (
              <button key="end" type="button" tabIndex={-1} data-place="end" aria-current={at === n} onClick={() => onShow(n)} className={cn(place, at === n ? shown : 'border-dashed')} style={style}>
                <span className="flex items-center gap-1.5 text-xs font-semibold">
                  <Flag className={cn('size-3.5', left === 0 ? 'text-success' : 'text-muted-foreground')} />
                  {left === 0 ? 'All settled' : 'The end'}
                </span>
                <span className="tabular truncate text-xs text-muted-foreground">{left === 0 ? 'What was chosen' : `${left.toLocaleString()} to go`}</span>
              </button>
            );
          const item = items[n];
          const done = item.chosen != null;
          return (
            <button
              key={n}
              type="button"
              tabIndex={-1}
              data-place={n}
              data-settled={done ? '' : undefined}
              aria-current={at === n}
              aria-label={`Page ${item.page}: ${item.main || 'nothing'} or ${item.second || 'nothing'}${done ? `, settled as ${item.chosen || 'nothing'}` : ', to settle'}`}
              onClick={() => onShow(n)}
              className={cn(place, at === n ? shown : done ? 'border-transparent bg-muted/50' : 'bg-card')}
              style={style}
            >
              <span className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
                <span className="tabular">
                  {n + 1} · p. {item.page}
                </span>
                <span className="grow" />
                {done ? (
                  item.placed === false ? (
                    <TriangleAlert className="size-3.5 text-warning" aria-label="Not placed in the text" />
                  ) : (
                    <span className="flex size-3.5 items-center justify-center rounded-full bg-success text-white">
                      <Check className="size-2.5" strokeWidth={4} />
                    </span>
                  )
                ) : (
                  <span className="size-2 rounded-full bg-warning" />
                )}
              </span>
              {done ? (
                <span className={cn('truncate text-xs font-medium', !item.chosen && 'italic')}>{item.chosen || 'nothing'}</span>
              ) : (
                <span className="truncate text-xs">
                  <span className={cn('font-medium', !item.main && 'italic')}>{item.main || 'nothing'}</span>
                  <span className="text-muted-foreground"> / </span>
                  <span className={cn('font-medium', !item.second && 'italic')}>{item.second || 'nothing'}</span>
                </span>
              )}
            </button>
          );
        })}
      </div>
    </nav>
  );
}
