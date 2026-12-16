import { Check, CircleHelp, Equal, Film, Star, X } from 'lucide-react';
import { memo, useCallback } from 'react';

import { CURRENT_RING, Filmstrip, STRIP_TALL } from '../shared/Filmstrip';
import { cn } from '../shared/cn';
import { type Cut, type Item, type Verdict, isPair, shape } from './types';

const TALL = STRIP_TALL;

const widthOf = (cut: Cut): number => Math.round(Math.min(Math.max(TALL * shape(cut.aspect), 40), 128));

const MARK: Record<Verdict, { tone: string; said: string }> = {
  keep: { tone: 'bg-success text-white', said: 'Kept' },
  maybe: { tone: 'bg-warning text-black', said: 'Maybe' },
  kill: { tone: 'bg-destructive text-white', said: 'Killed' },
};

/** A cut small: the middle one of its three stills, or its name when it has none. */
function Still({ cut, dim }: { cut: Cut; dim?: boolean }) {
  return cut.sheet ? (
    <div
      className={cn('h-full w-full bg-black bg-no-repeat transition-opacity', dim && 'opacity-45')}
      style={{ backgroundImage: `url("${cut.sheet}")`, backgroundSize: '300% 100%', backgroundPosition: '50% 0' }}
    />
  ) : (
    <div className={cn('flex h-full w-full flex-col items-center justify-center gap-0.5 bg-black/85 px-1 text-center text-white/70', dim && 'opacity-45')}>
      <Film className="size-3.5" />
      <span className="line-clamp-2 text-[9px] leading-tight break-all">{cut.title}</span>
    </div>
  );
}

const Tile = memo(function Tile({ item, n, current }: { item: Item; n: number; current: boolean }) {
  const pair = isPair(item);
  const said = pair ? null : item.said;
  const chose = pair ? item.said?.chose : null;
  return (
    <div className={cn('relative h-full w-full overflow-hidden rounded-md bg-black', current ? CURRENT_RING : 'opacity-90 hover:opacity-100')}>
      {pair ? (
        <div className="flex h-full w-full gap-px">
          <div className="min-w-0 flex-1">
            <Still cut={item.a} dim={chose === 'b'} />
          </div>
          <div className="min-w-0 flex-1">
            <Still cut={item.b} dim={chose === 'a'} />
          </div>
        </div>
      ) : (
        <Still cut={item} dim={said?.verdict === 'kill'} />
      )}
      <span className="tabular absolute bottom-0 left-0 rounded-tr-md bg-black/65 px-1 text-[10px] leading-4 font-medium text-white/90">{n + 1}</span>
      {said && (
        <span className={cn('absolute top-1 right-1 flex size-4 items-center justify-center rounded-full shadow', MARK[said.verdict].tone)} title={MARK[said.verdict].said} data-mark={said.verdict}>
          {said.verdict === 'keep' ? <Check className="size-3" strokeWidth={3} /> : said.verdict === 'kill' ? <X className="size-3" strokeWidth={3} /> : <CircleHelp className="size-3" strokeWidth={2.5} />}
        </span>
      )}
      {said?.stars ? (
        <span className="absolute right-0.5 bottom-0.5 flex items-center gap-px rounded bg-black/65 px-0.5 text-[10px] leading-4 text-white">
          {said.stars}
          <Star className="size-2.5 fill-warning text-warning" />
        </span>
      ) : null}
      {chose && (
        <span className="absolute top-1 right-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-primary px-1 text-[10px] font-bold text-primary-foreground shadow" data-mark={chose}>
          {chose === 'same' ? <Equal className="size-3" strokeWidth={3} /> : chose.toUpperCase()}
        </span>
      )}
    </div>
  );
});

/**
 * What is being gone through, in the row under the one shown: each cut small, as wide as its shape, with what
 * was said of it.
 */
export function Queue({ items, at, onShow }: { items: Item[]; at: number; onShow(n: number): void }) {
  const width = useCallback(
    (n: number) => {
      const item = items[n];
      return isPair(item) ? Math.min(widthOf(item.a) + widthOf(item.b) + 1, 200) : widthOf(item);
    },
    [items],
  );
  const name = (n: number) => {
    const item = items[n];
    return isPair(item) ? `${item.a.title} or ${item.b.title}` : item.title;
  };
  return (
    <Filmstrip
      label="The cuts being gone through"
      slot="queue"
      count={items.length}
      current={at}
      width={width}
      onShow={onShow}
      name={(n) => `${n + 1}: ${name(n)}`}
      title={name}
      attrs={(n) => ({ 'data-item': n })}
      tile={(n, current) => <Tile item={items[n]} n={n} current={current} />}
    />
  );
}
