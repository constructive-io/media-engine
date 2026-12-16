import { Button } from '@constructive-io/ui/button';
import { Pause, Play, Volume2, VolumeX } from 'lucide-react';
import { type KeyboardEvent as ReactKeyboardEvent, type PointerEvent as ReactPointerEvent, useEffect, useRef, useState } from 'react';

import { Hud } from '../shared/Hud';
import { cn } from '../shared/cn';
import { short } from '../shared/time';
import { Tip } from '../shared/Tip';
import type { Note } from './types';

const round = (t: number): number => Math.round(t * 100) / 100;

/** How a stretch is said: where it starts, where it ends and how long it is. */
export const stretchSaid = (span: [number, number]): string => `${short(span[0])} – ${short(span[1])} · ${(span[1] - span[0]).toFixed(1)} s`;

/**
 * What is under a video or a recording: play, the time, and its length as a line. A click on the line goes
 * there. A drag along it marks a stretch, and the ends of a marked stretch can be dragged; what is said next
 * (stars, pick, reject, a tag, a comment) is then said of that stretch.
 */
export function Timeline({
  media,
  notes,
  span,
  onSpan,
}: {
  media: HTMLMediaElement;
  notes: Note[];
  span: [number, number] | null;
  onSpan(span: [number, number] | null): void;
}) {
  const track = useRef<HTMLDivElement>(null);
  const head = useRef<HTMLDivElement>(null);
  const clock = useRef<HTMLSpanElement>(null);
  const [long, setLong] = useState(Number.isFinite(media.duration) ? media.duration : 0);
  const [playing, setPlaying] = useState(!media.paused);
  const [muted, setMuted] = useState(media.muted);
  const [dragging, setDragging] = useState<'new' | 'start' | 'end' | null>(null);
  const drag = useRef<{ kind: 'new' | 'start' | 'end'; x: number; t: number; moved: boolean; other: number } | null>(null);

  useEffect(() => {
    const read = () => {
      setLong(Number.isFinite(media.duration) ? media.duration : 0);
      setPlaying(!media.paused);
      setMuted(media.muted);
    };
    read();
    const names = ['loadedmetadata', 'durationchange', 'play', 'pause', 'ended', 'volumechange'];
    for (const name of names) media.addEventListener(name, read);
    let frame = 0;
    const tick = () => {
      frame = requestAnimationFrame(tick);
      const total = Number.isFinite(media.duration) ? media.duration : 0;
      if (head.current) head.current.style.left = `${total ? (100 * media.currentTime) / total : 0}%`;
      if (clock.current) clock.current.textContent = `${short(media.currentTime)} / ${short(total)}`;
    };
    frame = requestAnimationFrame(tick);
    return () => {
      for (const name of names) media.removeEventListener(name, read);
      cancelAnimationFrame(frame);
    };
  }, [media]);

  const at = (x: number): number => {
    const shape = track.current!.getBoundingClientRect();
    return round(long * Math.min(1, Math.max(0, (x - shape.left) / Math.max(shape.width, 1))));
  };
  const seek = (t: number) => {
    media.currentTime = Math.min(Math.max(t, 0), long);
  };

  const down = (kind: 'new' | 'start' | 'end') => (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!long || event.button !== 0) return;
    event.stopPropagation();
    event.preventDefault();
    track.current!.setPointerCapture(event.pointerId);
    const t = at(event.clientX);
    drag.current = { kind, x: event.clientX, t, moved: kind !== 'new', other: kind === 'start' ? (span?.[1] ?? long) : kind === 'end' ? (span?.[0] ?? 0) : t };
    if (kind !== 'new') {
      media.pause();
      setDragging(kind);
    }
  };
  const move = (event: ReactPointerEvent<HTMLDivElement>) => {
    const on = drag.current;
    if (!on) return;
    if (!on.moved && Math.abs(event.clientX - on.x) < 4) return;
    if (!on.moved) {
      on.moved = true;
      media.pause();
      setDragging('new');
    }
    const t = at(event.clientX);
    onSpan([Math.min(t, on.other), Math.max(t, on.other)]);
    seek(t);
  };
  const up = (event: ReactPointerEvent<HTMLDivElement>) => {
    const on = drag.current;
    if (!on) return;
    drag.current = null;
    setDragging(null);
    track.current?.releasePointerCapture(event.pointerId);
    if (!on.moved) return seek(on.t); // a click: go there
    const t = at(event.clientX);
    const next: [number, number] = [Math.min(t, on.other), Math.max(t, on.other)];
    if (next[1] - next[0] < 0.05) return onSpan(null);
    onSpan(next);
    seek(next[0]);
  };

  /** An end of the stretch moved with the arrow keys: a tenth of a second, a second with Shift. */
  const nudge = (which: 0 | 1) => (event: ReactKeyboardEvent) => {
    if (!span || (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight')) return;
    event.preventDefault();
    event.stopPropagation();
    const by = (event.key === 'ArrowRight' ? 1 : -1) * (event.shiftKey ? 1 : 0.1);
    const next: [number, number] = [...span];
    next[which] = round(Math.min(Math.max(span[which] + by, which ? span[0] + 0.05 : 0), which ? long : span[1] - 0.05));
    onSpan(next);
    seek(next[which]);
  };

  const share = (t: number) => `${long ? (100 * t) / long : 0}%`;
  const marks = notes.flatMap((note) =>
    note.spans
      .filter((one): one is [number | null, number | null] => !!one)
      .map((one, n) => ({
        key: `${note.id}-${n}`,
        from: one[0] ?? 0,
        to: one[1] ?? long,
        tone: note.kind === 'rating' ? 'bg-warning' : note.kind === 'moment' && note.value.label === 'pick' ? (note.sign === -1 ? 'bg-destructive' : 'bg-success') : 'bg-info',
      })),
  );

  return (
    <div className="flex items-center gap-3" data-slot="timeline">
      <Tip text={playing ? 'Pause' : 'Play'} keys="Space">
        <Button size="icon-sm" variant="outline" aria-label={playing ? 'Pause' : 'Play'} data-slot="play" onClick={() => (media.paused ? void media.play().catch(() => undefined) : media.pause())}>
          {playing ? <Pause /> : <Play />}
        </Button>
      </Tip>
      <span ref={clock} className="tabular w-28 shrink-0 text-xs text-muted-foreground">
        0:00.0 / {short(long)}
      </span>
      <div
        ref={track}
        data-slot="timeline-track"
        title="Click to go there. Drag to mark a stretch."
        onPointerDown={down('new')}
        onPointerMove={move}
        onPointerUp={up}
        onPointerCancel={up}
        className={cn('relative h-8 min-w-0 flex-1 touch-none', long ? 'cursor-crosshair' : 'opacity-50')}
      >
        <div className="absolute inset-x-0 top-1/2 h-2 -translate-y-1/2 rounded-full bg-muted" />
        {marks.map((mark) => (
          <div key={mark.key} className={cn('absolute top-1/2 h-2 min-w-1 -translate-y-1/2 rounded-full opacity-80', mark.tone)} style={{ left: share(mark.from), width: share(Math.max(0, mark.to - mark.from)) }} />
        ))}
        {span && (
          <div data-slot="stretch" className="absolute inset-y-0.5 rounded-sm border-2 border-primary bg-primary/15" style={{ left: share(span[0]), width: share(span[1] - span[0]) }}>
            {(['start', 'end'] as const).map((which, n) => (
              <div
                key={which}
                role="slider"
                tabIndex={0}
                aria-label={which === 'start' ? 'Where the stretch starts' : 'Where the stretch ends'}
                aria-valuemin={0}
                aria-valuemax={long}
                aria-valuenow={span[n]}
                aria-valuetext={short(span[n])}
                data-edge={which}
                title="Drag, or use the arrow keys, to move this end"
                onPointerDown={down(which)}
                onKeyDown={nudge(n as 0 | 1)}
                className={cn(
                  'absolute inset-y-0 z-10 w-3 cursor-ew-resize touch-none rounded-sm outline-none focus-visible:ring-2 focus-visible:ring-ring',
                  which === 'start' ? '-left-1.5' : '-right-1.5',
                )}
              >
                <div className="absolute inset-y-0 left-1/2 w-1.5 -translate-x-1/2 rounded-full bg-primary" />
              </div>
            ))}
            {dragging && <Hud className="bottom-full left-1/2 mb-2 -translate-x-1/2">{stretchSaid(span)}</Hud>}
          </div>
        )}
        <div ref={head} className="pointer-events-none absolute inset-y-0 z-10 w-0.5 -translate-x-1/2 rounded-full bg-foreground" />
      </div>
      <Tip text={muted ? 'Sound on' : 'Sound off'} keys="M">
        <Button size="icon-sm" variant="ghost" aria-label={muted ? 'Sound on' : 'Sound off'} onClick={() => (media.muted = !media.muted)}>
          {muted ? <VolumeX /> : <Volume2 />}
        </Button>
      </Tip>
    </div>
  );
}
