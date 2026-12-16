import { type ReactNode, useCallback, useEffect, useRef, useState } from 'react';

import { cn } from './cn';

export type Tone = 'good' | 'bad' | 'warm' | 'plain';
type Mark = { id: number; tone: Tone; icon?: ReactNode; text: ReactNode };

const TONES: Record<Tone, string> = {
  good: 'bg-success text-white',
  bad: 'bg-destructive text-white',
  warm: 'bg-warning text-black',
  plain: 'bg-foreground text-background',
};

/**
 * What was just said of the thing shown, stamped on it for a moment: the stars given, picked, rejected, done.
 * A key pressed is felt where the eye already is, and nothing has to be looked for in the bar under the picture.
 * It takes no clicks and is gone in under a second; a screen reader is told once.
 *
 * `const [mark, stamp] = useStamp()`: put `mark` inside the stage (which is `relative`), call `stamp(...)`.
 */
export function useStamp(): [ReactNode, (tone: Tone, text: ReactNode, icon?: ReactNode) => void] {
  const [shown, setShown] = useState<Mark | null>(null);
  const count = useRef(0);
  const timer = useRef(0);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const stamp = useCallback((tone: Tone, text: ReactNode, icon?: ReactNode) => {
    count.current += 1;
    setShown({ id: count.current, tone, icon, text });
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setShown(null), 950);
  }, []);
  const mark = shown && (
    <div className="pointer-events-none absolute inset-0 z-20 flex items-center justify-center" aria-live="polite" data-slot="stamped">
      <div key={shown.id} className={cn('stamp flex items-center gap-2 rounded-full px-5 py-2.5 text-lg font-semibold shadow-xl [&_svg]:size-5', TONES[shown.tone])} data-tone={shown.tone}>
        {shown.icon}
        {shown.text}
      </div>
    </div>
  );
  return [mark, stamp];
}
