import { Check, Flag, TriangleAlert } from 'lucide-react';

import { Filmstrip } from '../shared/Filmstrip';
import { cn } from '../shared/cn';
import type { Item } from './types';

const WIDE = 136;
const TALL = 52;

/**
 * Every disagreement in the row under the one shown, in the order of the document: its page, what the two
 * readers read, and whether it is settled. The last place of the row is the end: what was settled, all told.
 */
export function Places({ items, at, onShow }: { items: Item[]; at: number; onShow(at: number): void }) {
  const left = items.filter((item) => item.chosen == null).length;
  const place = 'flex h-full w-full flex-col justify-center gap-0.5 rounded-md border px-2.5 text-left transition-colors hover:bg-accent/50';
  const shown = 'border-primary bg-primary/10 ring-1 ring-primary hover:bg-primary/10';
  return (
    <Filmstrip
      label="The disagreements"
      slot="places"
      count={items.length + 1}
      current={at}
      width={WIDE}
      height={TALL}
      onShow={onShow}
      name={(n) => {
        const item = items[n];
        if (!item) return left === 0 ? 'The end: all settled' : `The end: ${left} to go`;
        return `Page ${item.page}: ${item.main || 'nothing'} or ${item.second || 'nothing'}${item.chosen != null ? `, settled as ${item.chosen || 'nothing'}` : ', to settle'}`;
      }}
      attrs={(n) => ({
        'data-place': n === items.length ? 'end' : n,
        'data-settled': items[n]?.chosen != null ? '' : undefined,
      })}
      tile={(n, current) => {
        const item = items[n];
        if (!item)
          return (
            <span className={cn(place, current ? shown : 'border-dashed')}>
              <span className="flex items-center gap-1.5 text-xs font-semibold">
                <Flag className={cn('size-3.5', left === 0 ? 'text-success' : 'text-muted-foreground')} />
                {left === 0 ? 'All settled' : 'The end'}
              </span>
              <span className="tabular truncate text-xs text-muted-foreground">{left === 0 ? 'What was chosen' : `${left.toLocaleString()} to go`}</span>
            </span>
          );
        const done = item.chosen != null;
        return (
          <span className={cn(place, current ? shown : done ? 'border-transparent bg-muted/50' : 'bg-card')}>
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
          </span>
        );
      }}
    />
  );
}
