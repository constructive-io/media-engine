import { type MouseEvent, useEffect, useLayoutEffect, useRef, useState } from 'react';

import { cn } from '../shared/cn';
import { Thumb } from './bits';
import { type FileRow, base, keyOf } from './types';

const WIDE = 104;
const GAP = 6;

/**
 * The files in a row under the one shown, the one shown in the middle. Only the thumbnails in sight are
 * drawn, so a folder of thousands is as quick as one of ten.
 */
export function Filmstrip({
  files,
  made,
  current,
  onShow,
  onMenu,
}: {
  files: FileRow[];
  made: string;
  current: string | null;
  onShow(file: FileRow): void;
  onMenu(file: FileRow, event: MouseEvent): void;
}) {
  const row = useRef<HTMLDivElement>(null);
  const [sight, setSight] = useState<[number, number]>([0, 0]);
  const at = files.findIndex((file) => keyOf(file) === current);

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
    if (!element || at < 0) return;
    element.scrollLeft = Math.max(0, at * (WIDE + GAP) + WIDE / 2 - element.clientWidth / 2);
  }, [at, files.length]);

  const first = Math.max(0, Math.floor(sight[0] / (WIDE + GAP)) - 4);
  const last = Math.min(files.length, Math.ceil((sight[0] + sight[1]) / (WIDE + GAP)) + 4);
  return (
    <nav ref={row} aria-label="Files" data-slot="filmstrip" className="h-[94px] shrink-0 overflow-x-auto overflow-y-hidden py-1.5">
      <div className="relative h-[78px]" style={{ width: Math.max(0, files.length * (WIDE + GAP) - GAP) }}>
        {files.slice(first, last).map((file, n) => {
          const key = keyOf(file);
          return (
            <button
              key={key}
              type="button"
              tabIndex={-1}
              data-file={key}
              data-current={key === current ? '' : undefined}
              aria-current={key === current}
              aria-label={base(file.name)}
              title={file.name}
              onClick={() => onShow(file)}
              onContextMenu={(event) => onMenu(file, event)}
              className={cn('absolute top-0 h-[78px] cursor-pointer rounded-md p-0.5 outline-none')}
              style={{ left: (first + n) * (WIDE + GAP), width: WIDE }}
            >
              <Thumb file={file} made={made} current={key === current} />
            </button>
          );
        })}
      </div>
    </nav>
  );
}
