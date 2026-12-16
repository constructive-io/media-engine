import { Button } from '@constructive-io/ui/button';
import { Slider } from '@constructive-io/ui/slider';
import { RotateCcw } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';

import { signed } from '../shared/time';

/**
 * A number set by sliding: its name, the slider, and the number as it moves. It is written when the slider is let
 * go, not at every step on the way. With `rest`, a small button puts it back to where the render leaves it.
 */
export function Dial({
  label,
  wide = 'w-24',
  value,
  min,
  max,
  step,
  unit = '',
  slot,
  rest,
  resting,
  pad,
  onSet,
}: {
  label: string;
  /** The room its name takes: a Tailwind width. */
  wide?: string;
  value: number;
  min: number;
  max: number;
  step: number;
  unit?: string;
  slot?: string;
  /** Called to put it back to the render's own choice. */
  rest?: () => void;
  /** It is at the render's own choice now. */
  resting?: boolean;
  /** Keep the room a way back would take, so it lines up with dials that have one. */
  pad?: boolean;
  onSet(value: number): void;
}) {
  const [live, setLive] = useState<number | null>(null);
  const moved = useRef<number | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const set = useRef(onSet);
  set.current = onSet;
  useEffect(() => () => window.clearTimeout(timer.current), []);
  // Let go, it is written a moment later: arrow keys held down, or pressed one after another, are one change.
  const commit = () => {
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => {
      const to = moved.current;
      moved.current = null;
      setLive(null);
      if (to != null && to !== value) set.current(Math.round(to * 1000) / 1000);
    }, 220);
  };
  const shown = live ?? value;
  return (
    <label className="flex items-center gap-3 text-sm" data-slot={slot}>
      <span className={`${wide} shrink-0`}>{label}</span>
      <Slider
        min={min}
        max={max}
        step={step}
        value={Math.min(Math.max(shown, min), max)}
        aria-label={label}
        onValueChange={(next) => {
          window.clearTimeout(timer.current);
          moved.current = Array.isArray(next) ? next[0] : next;
          setLive(moved.current);
        }}
        onValueCommitted={commit}
      />
      <span className="tabular w-16 shrink-0 text-right whitespace-nowrap text-xs text-muted-foreground">{resting && live == null ? 'as it is' : `${signed(shown)}${unit}`}</span>
      {rest && (
        <Button variant="ghost" size="icon-xs" aria-label={`${label}: back to as it is`} disabled={resting} onClick={rest} className={resting ? 'invisible' : undefined}>
          <RotateCcw />
        </Button>
      )}
      {!rest && pad && <span className="size-6 shrink-0" />}
    </label>
  );
}
