import { type MouseEvent, type ReactNode, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';

import { cn } from './cn';

/** The ring round the one a strip or a grid is on. */
export const CURRENT_RING = 'ring-2 ring-primary ring-offset-2 ring-offset-background';
/** The ring round each one selected, where several can be. */
export const SELECTED_RING = 'ring-3 ring-primary ring-offset-1 ring-offset-background';

/** How tall a thumbnail of a strip is, on every page. */
export const STRIP_TALL = 72;
const GAP = 6;

/**
 * The row along the bottom of a page: everything being gone through, small, the one shown ringed and kept in the
 * middle. A click shows one; the arrow keys, which the page owns, move along it. Only what is in sight is drawn,
 * so a row of thousands is as quick as one of ten.
 *
 * The page says how wide each one is and draws it; the row places them, keeps the one shown in sight, and
 * names each for a screen reader.
 */
export function Filmstrip({
  label,
  slot = 'filmstrip',
  count,
  current,
  width,
  height = STRIP_TALL,
  onShow,
  onMenu,
  name,
  title,
  attrs,
  tile,
}: {
  /** What the row holds, for a screen reader: `Files`, `Photographs`. */
  label: string;
  slot?: string;
  count: number;
  /** The one shown, counted from 0; -1 for none. */
  current: number;
  /** How wide each is, in pixels: one number for all, or each its own. */
  width: number | ((index: number) => number);
  height?: number;
  onShow(index: number): void;
  onMenu?(index: number, event: MouseEvent): void;
  name(index: number): string;
  title?(index: number): string | undefined;
  /** What a test or a style may find each one by. */
  attrs?(index: number): Record<string, string | number | undefined>;
  tile(index: number, current: boolean): ReactNode;
}) {
  const row = useRef<HTMLDivElement>(null);
  const [sight, setSight] = useState<[number, number]>([0, 0]);
  const even = typeof width === 'number' ? width : null;
  // Where each one starts, when they are not all one width.
  const lefts = useMemo(() => {
    if (typeof width === 'number') return null;
    const found: number[] = [];
    let left = 0;
    for (let index = 0; index < count; index += 1) {
      found.push(left);
      left += width(index) + GAP;
    }
    return found;
  }, [width, count]);
  const leftOf = (index: number): number => (lefts ? (lefts[index] ?? 0) : index * (even! + GAP));
  const widthOf = (index: number): number => (typeof width === 'number' ? width : width(index));
  const total = count ? leftOf(count - 1) + widthOf(count - 1) : 0;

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

  // The one shown is kept in sight, in the middle when there is room either side.
  useEffect(() => {
    const element = row.current;
    if (!element || current < 0 || current >= count) return;
    element.scrollLeft = Math.max(0, leftOf(current) + widthOf(current) / 2 - element.clientWidth / 2);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [current, count, lefts, even]);

  const [from, to] = [sight[0] - 400, sight[0] + sight[1] + 400];
  let first = 0;
  let last = count;
  if (even != null) {
    first = Math.max(0, Math.floor(from / (even + GAP)));
    last = Math.min(count, Math.ceil(to / (even + GAP)) + 1);
  }
  const tiles = [];
  for (let index = first; index < last; index += 1) {
    const left = leftOf(index);
    const wide = widthOf(index);
    if (left + wide < from || left > to) continue;
    tiles.push(
      <button
        key={index}
        type="button"
        tabIndex={-1}
        data-index={index}
        data-current={index === current ? '' : undefined}
        aria-current={index === current}
        aria-label={name(index)}
        title={title?.(index)}
        onClick={() => onShow(index)}
        onContextMenu={onMenu && ((event) => onMenu(index, event))}
        className={cn('absolute top-0 cursor-pointer rounded-md outline-none')}
        style={{ left, width: wide, height }}
        {...attrs?.(index)}
      >
        {tile(index, index === current)}
      </button>,
    );
  }
  return (
    <nav ref={row} aria-label={label} data-slot={slot} className="shrink-0 overflow-x-auto overflow-y-hidden border-t px-0.5 pt-2.5 pb-1.5" style={{ height: height + 10 + 6 + 12 }}>
      <div className="relative" style={{ width: total, height }}>
        {tiles}
      </div>
    </nav>
  );
}
