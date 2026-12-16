import { AudioLines } from 'lucide-react';
import { type PointerEvent as ReactPointerEvent, type ReactNode, useEffect, useLayoutEffect, useRef, useState } from 'react';

import { Backdrop } from '../shared/Backdrop';
import { cn } from '../shared/cn';
import { ready } from '../shared/preload';
import { Timeline } from './Timeline';
import { type FileRow, type Note, base } from './types';

export type Box = [number, number, number, number];

/** What a note says, in a few words, to write beside a place it marks. */
export function told(note: Note): string {
  const value = note.value || {};
  if (note.kind === 'rating') return '★'.repeat(value.stars || 0);
  if (note.kind === 'moment' && value.label === 'pick') return note.sign === -1 ? 'rejected' : 'picked';
  if (note.kind === 'comment' || note.kind === 'description') return String(value.text ?? '');
  if (note.kind === 'person') return note.who.join(', ') || 'someone';
  const words = value.label || value.text || value.reason || value.level || value.value || '';
  return [note.sign === -1 ? 'not' : '', String(words), note.who.join(', ')].filter(Boolean).join(' ');
}

/**
 * One file, as large as the window lets it be: the picture, or the player with its line under it. A place in
 * the picture is marked by dragging with Shift held (or with `marking` on); a stretch, on the line.
 */
export function Loupe({
  file,
  made,
  notes,
  span,
  box,
  marking,
  onSpan,
  onBox,
  onMedia,
  over,
}: {
  file: FileRow;
  made: string;
  notes: Note[];
  span: [number, number] | null;
  box: Box | null;
  marking: boolean;
  onSpan(span: [number, number] | null): void;
  onBox(box: Box | null, done: boolean): void;
  /** The player there is now, or null: the page's keys play it and read where it is. */
  onMedia(media: HTMLMediaElement | null): void;
  /** What lies over the picture for a moment: what was just said of it. */
  over?: ReactNode;
}) {
  const stage = useRef<HTMLDivElement>(null);
  const frame = useRef<HTMLDivElement>(null);
  const [room, setRoom] = useState<[number, number]>([0, 0]);
  const [natural, setNatural] = useState<[number, number] | null>(null);
  // The shape of the picture, known from its small copy before the picture itself is here: nothing jumps.
  const [shape, setShape] = useState<number | null>(null);
  const [sharp, setSharp] = useState(false);
  const [media, setMedia] = useState<HTMLMediaElement | null>(null);
  const [source, setSource] = useState<'first' | 'whole' | 'none'>('first');
  const [now, setNow] = useState(0);
  const [shift, setShift] = useState(false);
  const drawing = useRef<{ from: [number, number]; id: number } | null>(null);

  useLayoutEffect(() => {
    const element = stage.current!;
    const measure = () => setRoom([element.clientWidth, element.clientHeight]);
    measure();
    const watching = new ResizeObserver(measure);
    watching.observe(element);
    return () => watching.disconnect();
  }, []);

  useEffect(() => {
    const pressed = (event: KeyboardEvent) => event.key === 'Shift' && setShift(event.type === 'keydown');
    const left = () => setShift(false);
    window.addEventListener('keydown', pressed);
    window.addEventListener('keyup', pressed);
    window.addEventListener('blur', left);
    return () => {
      window.removeEventListener('keydown', pressed);
      window.removeEventListener('keyup', pressed);
      window.removeEventListener('blur', left);
    };
  }, []);

  // The places marked in a video are shown while it is at them.
  useEffect(() => {
    if (!media) return;
    const read = () => setNow(media.currentTime);
    for (const name of ['timeupdate', 'seeked']) media.addEventListener(name, read);
    return () => {
      for (const name of ['timeupdate', 'seeked']) media.removeEventListener(name, read);
    };
  }, [media]);

  const took = (element: HTMLMediaElement | null) => {
    setMedia(element);
    onMedia(element);
  };

  const address = `/media?i=${file.i}&v=${made}`;
  const small = file.kind === 'audio' ? null : `/thumb?i=${file.i}&v=${made}`;
  const picture = file.shown === 'image' || file.shown === 'preview';
  const whole = file.shown === 'image' || source === 'whole' ? address : `/preview?i=${file.i}&v=${made}`;
  // Made ready while the one before was looked at: shown at once, with nothing under it.
  const [held] = useState(() => (picture ? ready(whole) : null));
  // Where the picture sits in the room there is: as large as fits, in its own shape.
  let fit: { width: number; height: number } | null = null;
  if (natural && room[0] && room[1]) {
    const own = natural[0] / natural[1];
    const width = Math.min(room[0], room[1] * own, picture ? natural[0] * 2 : Infinity);
    fit = { width, height: width / own };
  } else if (shape && room[0] && room[1]) {
    const width = Math.min(room[0], room[1] * shape);
    fit = { width, height: width / shape };
  }

  const place = (event: ReactPointerEvent): [number, number] => {
    const shape = frame.current!.getBoundingClientRect();
    return [Math.min(1, Math.max(0, (event.clientX - shape.left) / shape.width)), Math.min(1, Math.max(0, (event.clientY - shape.top) / shape.height))];
  };
  const boxed = (from: [number, number], to: [number, number]): Box =>
    [Math.min(from[0], to[0]), Math.min(from[1], to[1]), Math.abs(to[0] - from[0]), Math.abs(to[1] - from[1])].map((one) => Math.round(one * 10000) / 10000) as Box;
  const down = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (file.shown === 'audio' || event.button !== 0) return;
    if (!(event.shiftKey || marking)) return;
    event.preventDefault();
    frame.current!.setPointerCapture(event.pointerId);
    drawing.current = { from: place(event), id: event.pointerId };
    media?.pause();
  };
  const move = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (drawing.current) onBox(boxed(drawing.current.from, place(event)), false);
  };
  const up = (event: ReactPointerEvent<HTMLDivElement>) => {
    const on = drawing.current;
    if (!on) return;
    drawing.current = null;
    frame.current?.releasePointerCapture(on.id);
    const made = boxed(on.from, place(event));
    onBox(made[2] < 0.01 || made[3] < 0.01 ? null : made, true);
  };

  const shown = notes.filter((note) => {
    if (!note.box && !note.point) return false;
    if (file.shown !== 'video') return true;
    return note.spans.some((one) => !one || ((one[0] ?? -Infinity) - 0.25 <= now && now <= (one[1] ?? Infinity) + 0.25));
  });

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2" data-slot="loupe">
      <div ref={stage} className="stage relative flex min-h-0 flex-1 items-center justify-center overflow-hidden rounded-lg select-none" data-slot="stage">
        <Backdrop src={small} />
        {file.shown === 'audio' ? (
          <div className="flex flex-col items-center gap-3 opacity-70">
            <AudioLines className="size-12" />
            <span className="max-w-md px-6 text-center text-sm break-all">{base(file.name)}</span>
            <audio key={address} ref={took} src={address} preload="auto" />
          </div>
        ) : (
          <div
            ref={frame}
            data-slot="frame"
            onPointerDown={down}
            onPointerMove={move}
            onPointerUp={up}
            onPointerCancel={up}
            className={cn('relative touch-none', (shift || marking) && 'cursor-crosshair', !fit && 'h-full w-full')}
            style={fit ?? undefined}
          >
            {file.shown === 'video' ? (
              <video
                key={address}
                ref={took}
                src={address}
                preload="auto"
                playsInline
                onLoadedMetadata={(event) => setNatural([event.currentTarget.videoWidth || 16, event.currentTarget.videoHeight || 9])}
                onClick={(event) => {
                  if (event.shiftKey || marking) return;
                  const video = event.currentTarget;
                  if (video.paused) void video.play().catch(() => undefined);
                  else video.pause();
                }}
                className="relative h-full w-full object-contain"
              />
            ) : source === 'none' ? (
              <div className="flex h-full w-full items-center justify-center p-8 text-center text-sm opacity-80">
                This browser cannot show this file. It can still be rated, tagged and moved.
              </div>
            ) : (
              <>
                {/* Its small copy, there at once (the strip already has it), until the picture itself is. */}
                {!held && !sharp && small && (
                  <img
                    alt=""
                    aria-hidden
                    draggable={false}
                    src={small}
                    data-slot="soft"
                    onLoad={(event) => setShape((event.currentTarget.naturalWidth || 1) / (event.currentTarget.naturalHeight || 1))}
                    onError={() => setSharp(true)}
                    className="absolute inset-0 h-full w-full object-contain"
                  />
                )}
                <img
                  key={`${address}-${source}`}
                  alt={base(file.name)}
                  draggable={false}
                  src={held ?? whole}
                  onLoad={(event) => {
                    setNatural([event.currentTarget.naturalWidth || 1, event.currentTarget.naturalHeight || 1]);
                    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) setSharp(true);
                  }}
                  onAnimationEnd={() => setSharp(true)}
                  onError={() => setSource(file.shown === 'preview' && source === 'first' ? 'whole' : 'none')}
                  className={cn('relative h-full w-full object-contain', !held && (natural ? 'sharpen' : 'opacity-0'))}
                />
              </>
            )}
            {shown.map((note) =>
              note.box ? (
                <div
                  key={note.id}
                  className="pointer-events-none absolute rounded-xs border-2 border-primary"
                  style={{ left: `${note.box[0] * 100}%`, top: `${note.box[1] * 100}%`, width: `${note.box[2] * 100}%`, height: `${note.box[3] * 100}%` }}
                >
                  {told(note) && <span className="absolute top-full -left-0.5 max-w-48 truncate rounded-b-sm bg-primary px-1 text-[11px] leading-4 text-primary-foreground">{told(note)}</span>}
                </div>
              ) : (
                <div key={note.id} className="pointer-events-none absolute size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-primary" style={{ left: `${note.point![0] * 100}%`, top: `${note.point![1] * 100}%` }} />
              ),
            )}
            {box && (
              <div
                data-slot="pending-box"
                className="pointer-events-none absolute rounded-xs border-2 border-dashed border-warning"
                style={{ left: `${box[0] * 100}%`, top: `${box[1] * 100}%`, width: `${box[2] * 100}%`, height: `${box[3] * 100}%` }}
              />
            )}
          </div>
        )}
        {over}
      </div>
      {media && <Timeline media={media} notes={notes} span={span} onSpan={onSpan} />}
    </div>
  );
}
