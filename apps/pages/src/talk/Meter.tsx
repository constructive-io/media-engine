import { useEffect, useRef } from 'react';

import { cn } from '../shared/cn';

const BARS = 36;
/** How often the newest bar is passed along, in milliseconds. */
const EVERY = 55;

/**
 * How loud it has just been, as a row of bars with now at the right. `read` is asked for the level (0 to 1)
 * as the bars are drawn; nothing of the page is drawn again for it.
 */
export function Meter({ read, className }: { read(): number; className?: string }) {
  const reading = useRef(read);
  reading.current = read;
  const row = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const bars = Array.from(row.current?.children ?? []) as HTMLElement[];
    const levels = new Array<number>(BARS).fill(0);
    let frame = 0;
    let last = 0;
    let loudest = 0;
    const draw = (now: number) => {
      frame = requestAnimationFrame(draw);
      // The room's own hum is left out of it, so quiet looks quiet.
      loudest = Math.max(loudest, Math.max(0, (reading.current() - 0.2) / 0.8));
      if (now - last >= EVERY) {
        last = now;
        levels.push(loudest);
        levels.shift();
        loudest = 0;
      }
      bars.forEach((bar, at) => {
        const shown = at === BARS - 1 ? Math.max(levels[at], loudest) : levels[at];
        bar.style.height = `${Math.max(10, Math.round(100 * Math.min(1, shown * 1.25)))}%`;
        bar.style.opacity = shown > 0.02 ? '1' : '0.45';
      });
    };
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, []);

  return (
    <div ref={row} aria-hidden data-slot="meter" className={cn('flex h-7 items-center justify-end gap-[3px] overflow-hidden', className)}>
      {Array.from({ length: BARS }, (_, at) => (
        <span key={at} className="w-[3px] shrink-0 rounded-full bg-current" style={{ height: '10%', opacity: 0.45 }} />
      ))}
    </div>
  );
}
