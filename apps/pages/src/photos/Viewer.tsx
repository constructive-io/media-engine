import { Popover, PopoverContent, PopoverTrigger } from '@constructive-io/ui/popover';
import { ImageOff } from 'lucide-react';
import { type PointerEvent as ReactPointerEvent, type ReactNode, useEffect, useLayoutEffect, useRef, useState } from 'react';

import { Backdrop } from '../shared/Backdrop';
import { Hud } from '../shared/Hud';
import { cn } from '../shared/cn';
import { NamePicker } from './bits';
import { FaceMenu, faceSaid } from './faces';
import { usePage } from './state';
import { type Face, type Photo, thumb } from './types';

export type Box = [number, number, number, number];

const placed = (box: { x: number; y: number; w: number; h: number }) => ({ left: `${box.x * 100}%`, top: `${box.y * 100}%`, width: `${box.w * 100}%`, height: `${box.h * 100}%` });

function FaceBox({ face, lit, onLit, onChanged }: { face: Face; lit: boolean; onLit(id: string | null): void; onChanged(): void }) {
  const [open, setOpen] = useState(false);
  const kind = face.ignored ? 'ignored' : face.name ? 'named' : face.suggestedName ? 'suggested' : face.clear ? 'unknown' : 'unclear';
  return (
    <FaceMenu face={face} onChanged={onChanged} onOpenChange={setOpen}>
      <button
        type="button"
        data-face={face.id}
        data-kind={kind}
        aria-label={`Face: ${faceSaid(face)}. Click to say who it is`}
        onMouseEnter={() => onLit(face.id)}
        onMouseLeave={() => onLit(null)}
        className={cn(
          'group/box absolute cursor-pointer rounded-sm border-2 outline-none transition-[box-shadow,border-color] focus-visible:ring-2 focus-visible:ring-white',
          kind === 'named' && 'border-white/80',
          kind === 'suggested' && 'border-dashed border-warning',
          kind === 'unknown' && 'border-primary',
          kind === 'unclear' && 'border-dashed border-white/50',
          kind === 'ignored' && 'border-dotted border-white/35',
          (lit || open) && 'shadow-[0_0_0_9999px_rgb(0_0_0/0.35)] z-10 border-solid border-white',
        )}
        style={placed(face)}
      >
        <span
          className={cn(
            'absolute top-full left-1/2 mt-1 max-w-44 -translate-x-1/2 truncate rounded-sm px-1.5 text-[11px] leading-[18px] font-medium whitespace-nowrap shadow-sm',
            kind === 'named' && 'bg-black/70 text-white',
            kind === 'suggested' && 'bg-warning text-black',
            kind === 'unknown' && 'bg-primary text-primary-foreground',
            (kind === 'unclear' || kind === 'ignored') && 'bg-black/60 text-white/80 opacity-0 group-hover/box:opacity-100 group-focus-visible/box:opacity-100',
            (lit || open) && 'opacity-100',
          )}
        >
          {faceSaid(face)}
        </span>
      </button>
    </FaceMenu>
  );
}

/**
 * One photograph, as large as the room lets it be, with a box on every face in it. A box is clicked to say whose
 * the face is; a face the model missed is drawn by dragging with Shift held (or with `drawing` on) and named there.
 */
export function Viewer({
  id,
  photo,
  boxes,
  ignored,
  drawing,
  lit,
  onLit,
  onChanged,
  onDrawn,
  over,
}: {
  id: string;
  /** Everything known of it, or null while it is asked for. */
  photo: Photo | null;
  /** Whether the faces are drawn on it. */
  boxes: boolean;
  /** Whether faces set aside are drawn too. */
  ignored: boolean;
  drawing: boolean;
  /** The face pointed at, here or in the list beside the photograph. */
  lit: string | null;
  onLit(id: string | null): void;
  onChanged(): void;
  /** A face was drawn and named: `who` is a person's id, or with `isNew` a name. */
  onDrawn(box: Box, who: string, isNew: boolean): void;
  /** What lies over the photograph for a moment: what was just said of it. */
  over?: ReactNode;
}) {
  const page = usePage();
  const stage = useRef<HTMLDivElement>(null);
  const frame = useRef<HTMLDivElement>(null);
  const [room, setRoom] = useState<[number, number]>([0, 0]);
  // What is known of the picture is kept with the photograph it is of, so one that is shown again at once (its
  // picture already here) is never taken for one still on its way.
  const [loaded, setLoaded] = useState<{ id: string; size: [number, number] | null } | null>(null);
  const natural = loaded?.id === id ? loaded.size : null;
  const failed = loaded?.id === id && !loaded.size;
  const [shift, setShift] = useState(false);
  const [pending, setPending] = useState<{ box: Box; done: boolean } | null>(null);
  const dragging = useRef<{ from: [number, number]; pointer: number } | null>(null);

  useLayoutEffect(() => {
    const element = stage.current!;
    const measure = () => setRoom([element.clientWidth, element.clientHeight]);
    measure();
    const watching = new ResizeObserver(measure);
    watching.observe(element);
    return () => watching.disconnect();
  }, []);

  useEffect(() => setPending(null), [id]);
  useEffect(() => {
    if (!drawing) setPending((was) => (was?.done ? was : null));
  }, [drawing]);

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

  let fit: { width: number; height: number } | null = null;
  if (natural && room[0] && room[1]) {
    const shape = natural[0] / natural[1];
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
    if (event.button !== 0 || !(event.shiftKey || drawing) || !fit) return;
    if ((event.target as HTMLElement).closest('[data-face]') && !drawing) return;
    event.preventDefault();
    frame.current!.setPointerCapture(event.pointerId);
    dragging.current = { from: place(event), pointer: event.pointerId };
    setPending(null);
  };
  const move = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (dragging.current) setPending({ box: boxed(dragging.current.from, place(event)), done: false });
  };
  const up = (event: ReactPointerEvent<HTMLDivElement>) => {
    const on = dragging.current;
    if (!on) return;
    dragging.current = null;
    frame.current?.releasePointerCapture(on.pointer);
    const made = boxed(on.from, place(event));
    setPending(made[2] < 0.01 || made[3] < 0.01 ? null : { box: made, done: true });
  };

  const faces = (photo?.faces ?? []).filter((face) => ignored || !face.ignored);
  const marking = drawing || shift;
  return (
    <div ref={stage} data-slot="viewer" className="stage relative flex min-h-0 flex-1 items-center justify-center overflow-hidden rounded-lg select-none">
      {!failed && <Backdrop key={id} src={thumb(id)} />}
      {failed ? (
        <div className="flex flex-col items-center gap-3 px-8 text-center text-sm" data-slot="viewer-missing">
          <ImageOff className="size-8" />
          <span>
            This photograph’s file could not be read. It may have been moved or removed since it was added.
            {photo && <span className="mt-1 block font-mono text-xs break-all opacity-60">{photo.path}</span>}
          </span>
        </div>
      ) : (
        <div ref={frame} data-slot="frame" onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} className={cn('relative touch-none', marking && 'cursor-crosshair', !fit && 'h-full w-full')} style={fit ?? undefined}>
          {/* The small copy, which the list has already shown, until the large one is here. */}
          <img key={`${id}-small`} alt="" draggable={false} src={thumb(id)} className={cn('absolute inset-0 h-full w-full object-contain blur-[2px] transition-opacity', natural && 'opacity-0')} />
          <img
            key={id}
            alt={photo?.name ?? ''}
            draggable={false}
            src={thumb(id, true)}
            onLoad={(event) => setLoaded({ id, size: [event.currentTarget.naturalWidth || 1, event.currentTarget.naturalHeight || 1] })}
            onError={() => setLoaded({ id, size: null })}
            className={cn('relative h-full w-full object-contain transition-opacity duration-150', !natural && 'opacity-0')}
          />
          {fit && boxes && !drawing && photo?.id === id && faces.map((face) => <FaceBox key={face.id} face={face} lit={lit === face.id} onLit={onLit} onChanged={onChanged} />)}
          {pending && !pending.done && (
            <div className="pointer-events-none absolute rounded-sm border-2 border-dashed border-warning" style={placed({ x: pending.box[0], y: pending.box[1], w: pending.box[2], h: pending.box[3] })}>
              <Hud className="bottom-full left-0 mb-2">Let go to name this face</Hud>
            </div>
          )}
          {pending?.done && (
            <Popover open onOpenChange={(open) => !open && setPending(null)}>
              <PopoverTrigger asChild>
                <button type="button" data-slot="pending-box" aria-label="The face you marked" className="absolute rounded-sm border-2 border-dashed border-warning" style={placed({ x: pending.box[0], y: pending.box[1], w: pending.box[2], h: pending.box[3] })} />
              </PopoverTrigger>
              <PopoverContent align="start" className="flex w-72 flex-col gap-2 p-3" data-slot="draw-menu">
                <div className="text-sm font-semibold">A face it missed</div>
                <NamePicker
                  names={page.names}
                  onPick={(who, isNew) => {
                    const box = pending.box;
                    setPending(null);
                    onDrawn(box, who, isNew);
                  }}
                />
              </PopoverContent>
            </Popover>
          )}
        </div>
      )}
      {over}
      {drawing && !pending && !failed && <Hud className="top-3 left-1/2 -translate-x-1/2">Drag over the face it missed · Esc to stop</Hud>}
    </div>
  );
}
