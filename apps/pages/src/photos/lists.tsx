import { type MouseEvent, useEffect, useLayoutEffect, useRef, useState } from 'react';

import { CURRENT_RING, Filmstrip, STRIP_TALL } from '../shared/Filmstrip';
import { cn } from '../shared/cn';
import { Tile } from './bits';
import { type Row, thumb } from './types';

const GAP = 8;

/**
 * Every photograph as a thumbnail, in rows. Only the rows in sight are drawn, and only they are asked for. A click
 * chooses one, a click with Shift everything up to it, with Cmd or Ctrl one more or one fewer; a double click
 * opens it.
 */
export function PhotoGrid({
  total,
  at,
  size,
  current,
  selected,
  onChoose,
  onOpen,
  onColumns,
}: {
  total: number;
  at(index: number): Row | undefined;
  /** How wide a thumbnail is, in pixels. */
  size: number;
  current: number;
  selected: Set<string>;
  onChoose(index: number, how: 'one' | 'range' | 'toggle'): void;
  onOpen(index: number): void;
  /** How many there are in a row now: the arrow keys move by it. */
  onColumns(columns: number): void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [sight, setSight] = useState<[number, number, number]>([0, 0, 0]);

  useLayoutEffect(() => {
    const element = box.current!;
    const read = () => setSight([element.scrollTop, element.clientHeight, element.clientWidth]);
    read();
    element.addEventListener('scroll', read, { passive: true });
    const watching = new ResizeObserver(read);
    watching.observe(element);
    return () => {
      element.removeEventListener('scroll', read);
      watching.disconnect();
    };
  }, []);

  const wide = Math.max(sight[2] - 2 * GAP, size);
  const columns = Math.max(1, Math.floor((wide + GAP) / (size + GAP)));
  const cell = (wide - (columns - 1) * GAP) / columns;
  const rows = Math.ceil(total / columns);
  useEffect(() => onColumns(columns), [columns, onColumns]);

  // The one the keys are on is kept in sight.
  useEffect(() => {
    const element = box.current;
    if (!element || current < 0) return;
    const top = GAP + Math.floor(current / columns) * (cell + GAP);
    if (top < element.scrollTop) element.scrollTop = top - GAP;
    else if (top + cell > element.scrollTop + element.clientHeight) element.scrollTop = top + cell + GAP - element.clientHeight;
  }, [current, columns, cell]);

  const first = Math.max(0, Math.floor((sight[0] - GAP) / (cell + GAP)) - 2);
  const last = Math.min(rows, Math.ceil((sight[0] + sight[1]) / (cell + GAP)) + 2);
  const cells = [];
  for (let index = first * columns; index < Math.min(total, last * columns); index += 1) {
    const row = at(index);
    const chosen = !!row && selected.has(row.id);
    cells.push(
      <div
        key={index}
        role="option"
        aria-selected={chosen}
        aria-label={row ? `${row.name}${row.people.length ? `: ${row.people.join(', ')}` : ''}` : 'Loading'}
        data-photo={row?.id}
        data-index={index}
        data-selected={chosen ? '' : undefined}
        data-current={index === current ? '' : undefined}
        title={row ? [row.name, row.people.join(', ')].filter(Boolean).join('\n') : undefined}
        onClick={(event: MouseEvent) => row && onChoose(index, event.shiftKey ? 'range' : event.metaKey || event.ctrlKey ? 'toggle' : 'one')}
        onDoubleClick={() => row && onOpen(index)}
        className={cn('absolute cursor-pointer rounded-md p-0.5 select-none', chosen && 'bg-primary/15')}
        style={{ left: GAP + (index % columns) * (cell + GAP), top: GAP + Math.floor(index / columns) * (cell + GAP), width: cell, height: cell }}
      >
        <Tile row={row} current={index === current} selected={chosen} />
      </div>,
    );
  }
  return (
    <div ref={box} data-slot="grid" role="listbox" aria-label="Photographs" aria-multiselectable className="min-h-0 flex-1 overflow-y-auto rounded-lg border bg-muted/30">
      <div className="relative" style={{ height: rows * (cell + GAP) + GAP }}>
        {cells}
      </div>
    </div>
  );
}

/**
 * Photographs in the row under the one shown. `at` gives each as the collection lists it; `idAt` serves a row of
 * photographs known only by id.
 */
export function PhotoStrip({
  total,
  at,
  idAt,
  current,
  onShow,
}: {
  total: number;
  at?(index: number): Row | undefined;
  /** For a row of photographs known only by id. */ idAt?(index: number): string | undefined;
  current: number;
  onShow(index: number): void;
}) {
  return (
    <Filmstrip
      label="Photographs"
      count={total}
      current={current}
      width={Math.round((STRIP_TALL * 4) / 3)}
      onShow={onShow}
      name={(index) => at?.(index)?.name ?? `Photograph ${index + 1}`}
      title={(index) => {
        const one = at?.(index);
        return one ? [one.name, one.people.join(', ')].filter(Boolean).join('\n') : undefined;
      }}
      attrs={(index) => ({ 'data-photo': at?.(index)?.id ?? idAt?.(index) })}
      tile={(index, shown) => {
        const id = idAt?.(index);
        return at ? (
          <Tile row={at(index)} current={shown} label={false} />
        ) : (
          <div className={cn('h-full w-full overflow-hidden rounded-md bg-muted', shown && CURRENT_RING)}>
            {id && <img alt="" loading="lazy" decoding="async" draggable={false} src={thumb(id)} className="h-full w-full bg-black/90 object-cover" />}
          </div>
        );
      }}
    />
  );
}
