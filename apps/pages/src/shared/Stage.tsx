import { type ReactNode, useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from 'react';

import { cn } from './cn';
import type { SequencePlayer } from './player';

/** Where a picture sits in the stage, in the stage's own pixels. */
export type Rect = { left: number; top: number; width: number; height: number };

/**
 * Where the player's pictures are shown, with whatever is drawn over them.
 *
 * `picture` is the size of the picture shown now ([width, height] of the recording, as the engine reads
 * it); `children` is given where that picture sits in the stage, so what it draws lands on the picture
 * and not on the bars beside it.
 */
export function Stage({
  player,
  picture,
  className = 'h-[46vh] min-h-56',
  children,
}: {
  player: SequencePlayer;
  /** How much room it takes: as tall as nearly half the window, unless the page says. */
  className?: string;
  picture: [number, number] | null;
  children?: (rect: Rect) => ReactNode;
}) {
  const stage = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState<[number, number]>([0, 0]);
  useSyncExternalStore(player.subscribe, player.snapshot);
  useEffect(() => player.mount(stage.current!), [player]);
  useLayoutEffect(() => {
    const element = stage.current!;
    const measure = () => setSize([element.clientWidth, element.clientHeight]);
    measure();
    const watching = new ResizeObserver(measure);
    watching.observe(element);
    return () => watching.disconnect();
  }, []);

  const clip = player.clips[player.cur];
  const unplayed = clip && !player.playable(clip) ? (clip.file == null ? clip.why : player.bad[clip.file]) : null;
  let rect: Rect | null = null;
  if (picture && size[0] && size[1] && !unplayed) {
    const [w, h] = size;
    const shape = picture[0] / picture[1];
    const width = Math.min(w, h * shape);
    rect = { left: (w - width) / 2, top: (h - width / shape) / 2, width, height: width / shape };
  }
  return (
    <div ref={stage} className={cn('relative overflow-hidden rounded-lg bg-black select-none', className)} data-slot="stage">
      {unplayed && (
        <div className="absolute inset-0 flex items-center justify-center p-8 text-center text-sm text-white/80">
          {unplayed}. Played, it is held for its {(clip.to - clip.from).toFixed(1)} s.
        </div>
      )}
      {rect && children?.(rect)}
    </div>
  );
}
