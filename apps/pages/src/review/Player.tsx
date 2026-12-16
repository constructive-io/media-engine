import { Button } from '@constructive-io/ui/button';
import { DropdownMenu, DropdownMenuContent, DropdownMenuLabel, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuTrigger } from '@constructive-io/ui/dropdown-menu';
import { Spinner } from '@constructive-io/ui/spinner';
import { Crosshair, EyeOff, Film, Pause, Play, RotateCcw, Volume2, VolumeX } from 'lucide-react';
import { type PointerEvent as ReactPointerEvent, type ReactNode, forwardRef, useEffect, useImperativeHandle, useLayoutEffect, useRef, useState } from 'react';

import { Hud } from '../shared/Hud';
import { Backdrop } from '../shared/Backdrop';
import { cn } from '../shared/cn';
import { short } from '../shared/time';
import { Tip } from '../shared/Tip';
import { type Correction, type Cut, shape } from './types';

export type Aim = 'look' | 'away';

export type PlayerHandle = {
  toggle(): void;
  play(): void;
  pause(): void;
  /** From the start again, playing. */
  restart(): void;
  /** Where it is, in the cut's own seconds; null when there is nothing to play. */
  now(): number | null;
  /** Go on, or back, by so many seconds. */
  seek(by: number): void;
  /** Go to a moment and stay there. */
  stand(t: number): void;
  playing(): boolean;
};

const SPEEDS = [1, 1.25, 1.5, 2];
const AIMS: Record<Aim, string> = { look: 'Look here', away: 'Not here' };

type Props = {
  cut: Cut;
  /** Play as soon as it is shown. */
  autoplay?: boolean;
  /** Smaller, for two side by side: a line to seek on and nothing else under the picture. */
  compact?: boolean;
  /** What a click on the picture says, when one is being asked for. */
  aiming?: Aim | null;
  onAimed?(how: Aim, point: [number, number], t: number): void;
  onAimOver?(): void;
  /** Drawn over the top left of the picture: what was said of the cut. */
  stamp?: ReactNode;
  /** Drawn at the end of the line under the picture. */
  more?: ReactNode;
  speed: number;
  muted: boolean;
  onSpeed?(speed: number): void;
  onMuted?(muted: boolean): void;
  onPlay?(): void;
  onEnded?(): void;
  className?: string;
};

/**
 * One cut, playing: its small copy as large as there is room for, a line under it to seek on with what was
 * said to be wrong marked where it was said, and a place in the picture pointed at with a click.
 */
export const Player = forwardRef<PlayerHandle, Props>(function Player(
  { cut, autoplay, compact, aiming, onAimed, onAimOver, stamp, more, speed, muted, onSpeed, onMuted, onPlay, onEnded, className },
  ref,
) {
  const stage = useRef<HTMLDivElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  const line = useRef<HTMLDivElement>(null);
  const fill = useRef<HTMLDivElement>(null);
  const knob = useRef<HTMLDivElement>(null);
  const clock = useRef<HTMLSpanElement>(null);
  const [room, setRoom] = useState<[number, number]>([0, 0]);
  const [natural, setNatural] = useState<[number, number] | null>(null);
  const [length, setLength] = useState<number>(cut.seconds && cut.seconds > 0 ? cut.seconds : 0);
  const [playing, setPlaying] = useState(false);
  const [waiting, setWaiting] = useState(!!cut.video);
  const [failed, setFailed] = useState(false);
  const [blocked, setBlocked] = useState(false);
  const [now, setNow] = useState(0);
  const [over, setOver] = useState<{ x: number; t: number } | null>(null);
  const [pointer, setPointer] = useState<{ x: number; y: number } | null>(null);
  const [menu, setMenu] = useState<{ x: number; y: number; point: [number, number]; t: number } | null>(null);
  const [pinged, setPinged] = useState<{ point: [number, number]; how: Aim } | null>(null);
  const handlers = useRef({ onPlay, onEnded });
  handlers.current = { onPlay, onEnded };
  const total = useRef(length);
  total.current = length;

  useLayoutEffect(() => {
    const element = stage.current!;
    const measure = () => setRoom([element.clientWidth, element.clientHeight]);
    measure();
    const watching = new ResizeObserver(measure);
    watching.observe(element);
    return () => watching.disconnect();
  }, []);

  useEffect(() => {
    const element = video.current;
    if (element) element.playbackRate = speed;
  }, [speed]);

  // Where it is, written every frame while it plays, with nothing drawn again for it.
  const draw = () => {
    const element = video.current;
    const t = element ? element.currentTime : 0;
    const share = total.current > 0 ? Math.min(Math.max(t / total.current, 0), 1) : 0;
    if (fill.current) fill.current.style.width = `${share * 100}%`;
    if (knob.current) knob.current.style.left = `${share * 100}%`;
    if (clock.current) clock.current.textContent = `${short(t)} / ${short(total.current)}`;
  };
  useEffect(() => {
    const element = video.current;
    if (!element) return;
    let frame = 0;
    const tick = () => {
      draw();
      frame = requestAnimationFrame(tick);
    };
    const started = () => {
      setPlaying(true);
      setBlocked(false);
      setWaiting(false);
      handlers.current.onPlay?.();
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(tick);
    };
    const stopped = () => {
      setPlaying(false);
      cancelAnimationFrame(frame);
      draw();
      setNow(element.currentTime);
    };
    const read = () => {
      if (Number.isFinite(element.duration) && element.duration > 0) setLength(element.duration);
      if (element.videoWidth && element.videoHeight) setNatural([element.videoWidth, element.videoHeight]);
      draw();
    };
    const moved = () => {
      draw();
      setNow(element.currentTime);
    };
    const ended = () => handlers.current.onEnded?.();
    const stalls = () => setWaiting(true);
    const flows = () => setWaiting(false);
    const broke = () => {
      setFailed(true);
      setWaiting(false);
    };
    element.addEventListener('play', started);
    element.addEventListener('pause', stopped);
    element.addEventListener('loadedmetadata', read);
    element.addEventListener('durationchange', read);
    element.addEventListener('seeked', moved);
    element.addEventListener('timeupdate', moved);
    element.addEventListener('ended', ended);
    element.addEventListener('waiting', stalls);
    element.addEventListener('canplay', flows);
    element.addEventListener('playing', flows);
    element.addEventListener('error', broke);
    if (element.readyState >= 1) read();
    if (element.readyState >= 3) flows();
    if (autoplay) element.play().catch(() => setBlocked(true));
    return () => {
      cancelAnimationFrame(frame);
      for (const [name, heard] of [
        ['play', started],
        ['pause', stopped],
        ['loadedmetadata', read],
        ['durationchange', read],
        ['seeked', moved],
        ['timeupdate', moved],
        ['ended', ended],
        ['waiting', stalls],
        ['canplay', flows],
        ['playing', flows],
        ['error', broke],
      ] as const)
        element.removeEventListener(name, heard);
    };
    // The player is made again for another cut (its key): this runs once for each.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(draw, [length]);

  const toggle = () => {
    const element = video.current;
    if (!element) return;
    if (element.paused) element.play().catch(() => setBlocked(true));
    else element.pause();
  };
  const stand = (t: number) => {
    const element = video.current;
    if (!element) return;
    element.currentTime = Math.min(Math.max(t, 0), Math.max(total.current - 0.01, 0));
    draw();
  };
  useImperativeHandle(ref, () => ({
    toggle,
    play: () => void video.current?.play().catch(() => setBlocked(true)),
    pause: () => video.current?.pause(),
    restart: () => {
      const element = video.current;
      if (!element) return;
      element.currentTime = 0;
      element.play().catch(() => setBlocked(true));
    },
    now: () => (video.current && !failed ? video.current.currentTime : null),
    seek: (by) => video.current && stand(video.current.currentTime + by),
    stand: (t) => {
      video.current?.pause();
      stand(t);
    },
    playing: () => !!video.current && !video.current.paused,
  }));

  // Where the picture sits in the room there is: as large as fits, in its own shape.
  const ratio = natural ? natural[0] / natural[1] : shape(cut.aspect);
  let rect: { left: number; top: number; width: number; height: number } | null = null;
  if (room[0] && room[1]) {
    const width = Math.min(room[0], room[1] * ratio);
    rect = { left: (room[0] - width) / 2, top: (room[1] - width / ratio) / 2, width, height: width / ratio };
  }
  const placeOf = (event: { clientX: number; clientY: number }): { x: number; y: number; point: [number, number] } | null => {
    if (!rect || !stage.current) return null;
    const box = stage.current.getBoundingClientRect();
    const x = event.clientX - box.left;
    const y = event.clientY - box.top;
    const point: [number, number] = [(x - rect.left) / rect.width, (y - rect.top) / rect.height];
    if (point[0] < 0 || point[0] > 1 || point[1] < 0 || point[1] > 1) return null;
    return { x, y, point: [Math.round(point[0] * 10000) / 10000, Math.round(point[1] * 10000) / 10000] };
  };
  const say = (how: Aim, point: [number, number], t: number) => {
    setPinged({ point, how });
    window.setTimeout(() => setPinged(null), 1400);
    onAimed?.(how, point, t);
  };

  // A place being asked for: Escape, or a press anywhere else, lets go of it.
  useEffect(() => {
    if (!aiming && !menu) return;
    const pressed = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      event.stopPropagation();
      setMenu(null);
      onAimOver?.();
    };
    window.addEventListener('keydown', pressed, true);
    return () => window.removeEventListener('keydown', pressed, true);
  }, [aiming, menu, onAimOver]);
  useEffect(() => {
    if (aiming) video.current?.pause();
    else setPointer(null);
  }, [aiming]);

  const seekTo = (event: ReactPointerEvent) => {
    const box = line.current!.getBoundingClientRect();
    const share = Math.min(Math.max((event.clientX - box.left) / box.width, 0), 1);
    return { x: share * box.width, t: share * total.current };
  };
  const dragging = useRef(false);
  const can = !!cut.video && !failed;
  const marks = cut.corrections.filter((one) => one.t != null && length > 0);
  // The places pointed at near the moment it stands on are shown while it stands there.
  const places = playing ? [] : cut.corrections.filter((one): one is Correction & { point: [number, number]; t: number } => !!one.point && one.t != null && Math.abs(one.t - now) <= 1);

  return (
    <div className={cn('flex min-h-0 min-w-0 flex-col gap-2', className)} data-slot="player" data-cut={cut.id} data-playing={playing ? '' : undefined}>
      <div
        ref={stage}
        data-slot="stage"
        className={cn('stage relative min-h-0 flex-1 overflow-hidden rounded-lg select-none', aiming && can && 'cursor-crosshair')}
        onPointerMove={(event) => {
          if (!aiming) return;
          const at = placeOf(event);
          setPointer(at ? { x: at.x, y: at.y } : null);
        }}
        onPointerLeave={() => setPointer(null)}
        onClick={(event) => {
          if (menu) return setMenu(null);
          if (!can) return;
          if (aiming) {
            const at = placeOf(event);
            if (at) say(aiming, at.point, video.current?.currentTime ?? 0);
            return;
          }
          toggle();
        }}
        onContextMenu={(event) => {
          if (!can || !onAimed) return;
          const at = placeOf(event);
          if (!at) return;
          event.preventDefault();
          video.current?.pause();
          setMenu({ ...at, t: video.current?.currentTime ?? 0 });
        }}
      >
        <Backdrop src={cut.sheet ?? null} />
        {cut.video && !failed ? (
          <video ref={video} src={cut.video} playsInline preload="auto" muted={muted} className="absolute inset-0 h-full w-full object-contain" />
        ) : (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 p-6 text-center" data-slot="no-video">
            <Film className="size-7 opacity-60" />
            <div className="text-sm font-medium">{failed ? 'This browser cannot play this cut’s small copy' : 'No small copy of this cut'}</div>
            <div className="max-w-xs text-xs opacity-75">{failed ? 'It can still be answered from its stills and its script.' : 'The run made none, or it is not in the run’s folder now. Its stills and its script are beside it.'}</div>
            {cut.sheet && <img src={cut.sheet} alt="Three stills of the cut" className="mt-2 max-h-[45%] max-w-full rounded-md" />}
          </div>
        )}
        {stamp && rect && (
          <div className="pointer-events-none absolute z-10" style={{ left: Math.max(rect.left, 0) + 10, top: Math.max(rect.top, 0) + 10 }}>
            {stamp}
          </div>
        )}
        {can && waiting && !blocked && (
          <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
            <div className="rounded-full bg-black/55 p-3 text-white">
              <Spinner className="size-6" />
            </div>
          </div>
        )}
        {can && blocked && !playing && (
          <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
            <div className="flex size-16 items-center justify-center rounded-full bg-white/90 text-black shadow-lg">
              <Play className="ml-1 size-7 fill-current" />
            </div>
          </div>
        )}
        {rect &&
          places.map((one) => (
            <span
              key={one.id}
              title={`${one.said} at ${short(one.t)}`}
              className={cn('pointer-events-none absolute z-10 size-4 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white shadow', one.what === 'look' ? 'bg-success' : 'bg-destructive')}
              style={{ left: rect.left + one.point[0] * rect.width, top: rect.top + one.point[1] * rect.height }}
            />
          ))}
        {rect && pinged && (
          <span
            className={cn('pointer-events-none absolute z-10 size-8 -translate-x-1/2 -translate-y-1/2 animate-ping rounded-full border-2', pinged.how === 'look' ? 'border-success' : 'border-destructive')}
            style={{ left: rect.left + pinged.point[0] * rect.width, top: rect.top + pinged.point[1] * rect.height }}
          />
        )}
        {aiming && can && (
          <>
            <div className="pointer-events-none absolute inset-x-0 top-3 z-20 flex justify-center px-3" data-slot="aiming">
              <div className="flex items-center gap-2 rounded-full bg-foreground px-3 py-1.5 text-xs font-medium text-background shadow-lg">
                {aiming === 'look' ? <Crosshair className="size-3.5" /> : <EyeOff className="size-3.5" />}
                {aiming === 'look' ? 'Click where the cut should look' : 'Click what the cut should stay away from'}
                <span className="opacity-60">Esc to leave</span>
              </div>
            </div>
            {pointer && (
              <Hud style={{ left: pointer.x + 14, top: pointer.y + 14 }}>
                {AIMS[aiming]} · {short(video.current?.currentTime ?? 0)}
              </Hud>
            )}
          </>
        )}
        {menu && (
          <div
            data-slot="place-menu"
            role="menu"
            aria-label="This place, at this moment"
            className="absolute z-30 flex flex-col gap-0.5 rounded-lg border bg-popover p-1 text-popover-foreground shadow-xl"
            style={{ left: Math.min(menu.x, Math.max(room[0] - 170, 0)), top: Math.min(menu.y, Math.max(room[1] - 96, 0)) }}
            onClick={(event) => event.stopPropagation()}
          >
            <div className="tabular px-2 py-1 text-xs text-muted-foreground">This place, at {short(menu.t)}</div>
            {(['look', 'away'] as const).map((how) => (
              <button
                key={how}
                type="button"
                role="menuitem"
                data-aim={how}
                className="flex items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm outline-none hover:bg-accent focus-visible:bg-accent"
                onClick={() => {
                  say(how, menu.point, menu.t);
                  setMenu(null);
                }}
              >
                {how === 'look' ? <Crosshair className="size-4 text-success" /> : <EyeOff className="size-4 text-destructive" />}
                {AIMS[how]}
              </button>
            ))}
          </div>
        )}
        {menu && <span className="pointer-events-none absolute z-20 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white bg-primary shadow" style={{ left: menu.x, top: menu.y }} />}
      </div>

      <div className={cn('flex shrink-0 items-center', compact ? 'gap-2' : 'gap-3')} data-slot="transport">
        <Tip text={playing ? 'Pause' : 'Play'} keys="Space">
          <Button variant={compact ? 'ghost' : 'outline'} size="icon-sm" aria-label={playing ? 'Pause' : 'Play'} disabled={!can} onClick={toggle} data-slot="play">
            {playing ? <Pause /> : <Play />}
          </Button>
        </Tip>
        {!compact && (
          <Tip text="From the start" keys="R">
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label="From the start"
              disabled={!can}
              data-slot="restart"
              onClick={() => {
                const element = video.current;
                if (!element) return;
                element.currentTime = 0;
                element.play().catch(() => setBlocked(true));
              }}
            >
              <RotateCcw />
            </Button>
          </Tip>
        )}
        <div
          ref={line}
          data-slot="seek"
          role="slider"
          tabIndex={-1}
          aria-label="Where it is in the cut"
          aria-valuemin={0}
          aria-valuemax={Math.round(length)}
          aria-valuenow={Math.round(now)}
          aria-disabled={!can}
          className={cn('group relative h-7 min-w-0 flex-1 touch-none', can ? 'cursor-pointer' : 'opacity-40')}
          onPointerDown={(event) => {
            if (!can) return;
            dragging.current = true;
            event.currentTarget.setPointerCapture(event.pointerId);
            const at = seekTo(event);
            setOver(at);
            stand(at.t);
          }}
          onPointerMove={(event) => {
            if (!can) return;
            const at = seekTo(event);
            setOver(at);
            if (dragging.current) stand(at.t);
          }}
          onPointerUp={() => (dragging.current = false)}
          onPointerCancel={() => (dragging.current = false)}
          onPointerLeave={() => !dragging.current && setOver(null)}
        >
          <div className="absolute inset-x-0 top-1/2 h-1.5 -translate-y-1/2 overflow-hidden rounded-full bg-muted">
            <div ref={fill} className="h-full w-0 rounded-full bg-primary" />
          </div>
          {marks.map((one) => (
            <span
              key={one.id}
              data-mark={one.what}
              title={`${one.said} at ${short(one.t ?? 0)}`}
              className="pointer-events-none absolute top-1/2 z-[1] size-2 -translate-x-1/2 -translate-y-1/2 rounded-full bg-warning ring-2 ring-background"
              style={{ left: `${Math.min(Math.max((one.t ?? 0) / length, 0), 1) * 100}%` }}
            />
          ))}
          <div ref={knob} className={cn('pointer-events-none absolute top-1/2 z-[2] size-3 -translate-x-1/2 -translate-y-1/2 rounded-full bg-primary shadow ring-2 ring-background transition-transform', can ? 'scale-0 group-hover:scale-100' : 'hidden', over && 'scale-100')} style={{ left: 0 }} />
          {over && can && (
            <Hud className="bottom-full mb-1 -translate-x-1/2" style={{ left: over.x }}>
              {short(over.t)}
            </Hud>
          )}
        </div>
        <span ref={clock} className={cn('tabular shrink-0 text-muted-foreground', compact ? 'text-[11px]' : 'text-xs')} data-slot="clock">
          {short(0)} / {short(length)}
        </span>
        {!compact && onSpeed && (
          <DropdownMenu>
            <Tip text="How fast it plays">
              <DropdownMenuTrigger asChild>
                <Button variant="ghost" size="sm" className="tabular w-12 px-0 max-sm:hidden" aria-label={`Speed: ${speed}×`} data-slot="speed">
                  {speed}×
                </Button>
              </DropdownMenuTrigger>
            </Tip>
            <DropdownMenuContent align="end" side="top" className="w-36">
              <DropdownMenuLabel>Speed</DropdownMenuLabel>
              <DropdownMenuRadioGroup value={String(speed)} onValueChange={(value) => onSpeed(Number(value))}>
                {SPEEDS.map((one) => (
                  <DropdownMenuRadioItem key={one} value={String(one)} closeOnClick>
                    {one}×
                  </DropdownMenuRadioItem>
                ))}
              </DropdownMenuRadioGroup>
            </DropdownMenuContent>
          </DropdownMenu>
        )}
        {!compact && onMuted && (
          <Tip text={muted ? 'Sound on' : 'Sound off'}>
            <Button variant="ghost" size="icon-sm" aria-label={muted ? 'Sound on' : 'Sound off'} aria-pressed={muted} onClick={() => onMuted(!muted)} data-slot="mute">
              {muted ? <VolumeX /> : <Volume2 />}
            </Button>
          </Tip>
        )}
        {more}
      </div>
    </div>
  );
});
