import { type MouseEvent, useEffect, useLayoutEffect, useRef, useState } from 'react';

import { cn } from '../shared/cn';
import { Thumb } from './bits';
import { type FileRow, base, keyOf } from './types';

const GAP = 10;
const LABEL = 22;

/**
 * Every file as a thumbnail, in rows. Only the rows in sight are drawn. A click chooses one, a click with
 * Shift everything up to it, with Cmd or Ctrl one more or one fewer; a double click opens it.
 */
export function Grid({
  files,
  made,
  size,
  current,
  selected,
  onChoose,
  onOpen,
  onMenu,
  onColumns,
}: {
  files: FileRow[];
  made: string;
  /** How wide a thumbnail is, in pixels. */
  size: number;
  current: string | null;
  selected: Set<string>;
  onChoose(file: FileRow, how: 'one' | 'range' | 'toggle'): void;
  onOpen(file: FileRow): void;
  onMenu(file: FileRow, event: MouseEvent): void;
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
  const high = Math.round(cell * 0.75) + LABEL;
  const rows = Math.ceil(files.length / columns);
  useEffect(() => onColumns(columns), [columns, onColumns]);

  // The one the keys are on is kept in sight.
  const at = files.findIndex((file) => keyOf(file) === current);
  useEffect(() => {
    const element = box.current;
    if (!element || at < 0) return;
    const top = GAP + Math.floor(at / columns) * (high + GAP);
    if (top < element.scrollTop) element.scrollTop = top - GAP;
    else if (top + high > element.scrollTop + element.clientHeight) element.scrollTop = top + high + GAP - element.clientHeight;
  }, [at, columns, high]);

  const first = Math.max(0, Math.floor((sight[0] - GAP) / (high + GAP)) - 2);
  const last = Math.min(rows, Math.ceil((sight[0] + sight[1]) / (high + GAP)) + 2);
  return (
    <div ref={box} data-slot="grid" role="listbox" aria-label="Files" aria-multiselectable className="min-h-0 flex-1 overflow-y-auto rounded-lg border bg-muted/30">
      <div className="relative" style={{ height: rows * (high + GAP) + GAP }}>
        {files.slice(first * columns, last * columns).map((file, n) => {
          const index = first * columns + n;
          const key = keyOf(file);
          const chosen = selected.has(key);
          return (
            <div
              key={key}
              role="option"
              aria-selected={chosen}
              aria-label={base(file.name)}
              data-file={key}
              data-selected={chosen ? '' : undefined}
              data-current={key === current ? '' : undefined}
              title={file.name}
              onClick={(event) => onChoose(file, event.shiftKey ? 'range' : event.metaKey || event.ctrlKey ? 'toggle' : 'one')}
              onDoubleClick={() => onOpen(file)}
              onContextMenu={(event) => onMenu(file, event)}
              className={cn('absolute flex cursor-pointer flex-col rounded-md select-none', chosen && 'bg-primary/10')}
              style={{ left: GAP + (index % columns) * (cell + GAP), top: GAP + Math.floor(index / columns) * (high + GAP), width: cell, height: high }}
            >
              <div className="min-h-0 flex-1 p-0.5">
                <Thumb file={file} made={made} current={key === current} selected={chosen} />
              </div>
              <div className={cn('truncate px-1 text-center text-xs leading-[22px]', chosen ? 'font-medium text-foreground' : 'text-muted-foreground')}>{base(file.name)}</div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
