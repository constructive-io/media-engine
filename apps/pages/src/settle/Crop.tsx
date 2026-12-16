import { ImageOff, Minus, Plus, ScanSearch } from 'lucide-react';
import { type PointerEvent as ReactPointerEvent, type ReactNode, forwardRef, useCallback, useEffect, useImperativeHandle, useLayoutEffect, useRef, useState } from 'react';

import { Tip } from '../shared/Tip';
import { cn } from '../shared/cn';
import type { Box } from './types';

export type CropHandle = {
  /** Closer (`by` over 1) or further, about the middle of what is shown. */
  zoom(by: number): void;
  /** Back to how it was first shown: on the line the disagreement is in. */
  reset(): void;
};

/** How large the crop is drawn, and where its top left corner is in the stage. */
type View = { scale: number; x: number; y: number };

const CLOSEST = 8;

/** The view kept inside the stage: a crop smaller than the stage sits in its middle, a larger one fills it. */
function held(view: View, room: [number, number], natural: [number, number]): View {
  const wide = natural[0] * view.scale;
  const tall = natural[1] * view.scale;
  return {
    scale: view.scale,
    x: wide <= room[0] ? (room[0] - wide) / 2 : Math.min(0, Math.max(room[0] - wide, view.x)),
    y: tall <= room[1] ? (room[1] - tall) / 2 : Math.min(0, Math.max(room[1] - tall, view.y)),
  };
}

/**
 * The crop of the page a disagreement is on, to look closely at: pinch or hold ⌘/Ctrl and scroll to come
 * closer, drag to move about, double-click to come close to a place or to go back. It starts on the line the
 * disagreement is in, as large as shows the whole line. The label the engine draws above a crop is left out:
 * the page says the same beside it.
 */
export const Crop = forwardRef<CropHandle, { src: string | null; label: number; box: Box | null; page: number; none: ReactNode }>(function Crop({ src, label, box, page, none }, ref) {
  const stage = useRef<HTMLDivElement>(null);
  const [room, setRoom] = useState<[number, number]>([0, 0]);
  const [natural, setNatural] = useState<[number, number] | null>(null);
  const [moved, setMoved] = useState<View | null>(null); // null: as it was first shown, whatever size the window is
  const [failed, setFailed] = useState(false);
  const [smooth, setSmooth] = useState(false);
  const drag = useRef<{ id: number; x: number; y: number; from: View } | null>(null);
  const [dragging, setDragging] = useState(false);

  useLayoutEffect(() => {
    const element = stage.current!;
    const measure = () => setRoom([element.clientWidth, element.clientHeight]);
    measure();
    const watching = new ResizeObserver(measure);
    watching.observe(element);
    return () => watching.disconnect();
  }, []);

  const ready = natural != null && room[0] > 0 && room[1] > 0;
  /** The whole crop in the stage: it is never drawn smaller. */
  const whole = ready ? Math.min(room[0] / natural[0], room[1] / natural[1]) : 1;
  /** On the line: as large as shows all of it with a little room either side, and no taller than the stage. */
  const first = useCallback((): View => {
    if (!natural) return { scale: 1, x: 0, y: 0 };
    const pad = 16;
    const all = Math.min((room[0] - pad * 2) / natural[0], (room[1] - pad * 2) / natural[1]);
    if (!box || box[2] <= 0) return held({ scale: Math.max(all, 0.01), x: 0, y: 0 }, room, natural);
    const scale = Math.max(all, Math.min((room[0] - pad * 2) / (box[2] * natural[0]), (room[1] - pad * 2) / natural[1], 3));
    const middle = [(box[0] + box[2] / 2) * natural[0] * scale, (box[1] + box[3] / 2) * natural[1] * scale];
    return held({ scale, x: room[0] / 2 - middle[0], y: room[1] / 2 - middle[1] }, room, natural);
  }, [natural, room, box]);
  const view = ready ? held(moved ?? first(), room, natural) : null;

  const zoomAt = useCallback(
    (by: number, at: [number, number] | null, gently: boolean) => {
      if (!natural || !room[0]) return;
      const from = held(moved ?? first(), room, natural);
      const scale = Math.min(Math.max(CLOSEST, whole), Math.max(Math.min(whole, from.scale), from.scale * by));
      const [px, py] = at ?? [room[0] / 2, room[1] / 2];
      setSmooth(gently);
      setMoved(held({ scale, x: px - ((px - from.x) * scale) / from.scale, y: py - ((py - from.y) * scale) / from.scale }, room, natural));
    },
    [natural, room, moved, first, whole],
  );

  useImperativeHandle(
    ref,
    () => ({
      zoom: (by) => zoomAt(by, null, true),
      reset: () => {
        setSmooth(true);
        setMoved(null);
      },
    }),
    [zoomAt],
  );

  // The wheel is the stage's while a crop is in it: a browser must be told so before it scrolls or zooms the page.
  const wheel = useRef<(event: WheelEvent) => void>(() => undefined);
  wheel.current = (event) => {
    if (!natural) return;
    event.preventDefault();
    const shape = stage.current!.getBoundingClientRect();
    if (event.ctrlKey || event.metaKey) return zoomAt(Math.exp(-event.deltaY * 0.01), [event.clientX - shape.left, event.clientY - shape.top], false);
    const from = held(moved ?? first(), room, natural);
    setSmooth(false);
    setMoved(held({ ...from, x: from.x - event.deltaX, y: from.y - event.deltaY }, room, natural));
  };
  useEffect(() => {
    const element = stage.current!;
    const turned = (event: WheelEvent) => wheel.current(event);
    element.addEventListener('wheel', turned, { passive: false });
    return () => element.removeEventListener('wheel', turned);
  }, []);

  const down = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!view || event.button !== 0 || (event.target as HTMLElement).closest('button')) return;
    stage.current!.setPointerCapture(event.pointerId);
    drag.current = { id: event.pointerId, x: event.clientX, y: event.clientY, from: view };
  };
  const move = (event: ReactPointerEvent<HTMLDivElement>) => {
    const on = drag.current;
    if (!on || !natural) return;
    if (!dragging && Math.hypot(event.clientX - on.x, event.clientY - on.y) < 3) return;
    setDragging(true);
    setSmooth(false);
    setMoved(held({ ...on.from, x: on.from.x + event.clientX - on.x, y: on.from.y + event.clientY - on.y }, room, natural));
  };
  const up = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!drag.current) return;
    stage.current?.releasePointerCapture(event.pointerId);
    drag.current = null;
    setDragging(false);
  };
  const twice = (event: React.MouseEvent<HTMLDivElement>) => {
    if (!view || (event.target as HTMLElement).closest('button')) return;
    if (moved) {
      setSmooth(true);
      return setMoved(null);
    }
    const shape = stage.current!.getBoundingClientRect();
    zoomAt(2, [event.clientX - shape.left, event.clientY - shape.top], true);
  };

  const shown = src != null && !failed;
  const control = 'flex size-7 items-center justify-center rounded-sm outline-none hover:bg-white/15 focus-visible:ring-2 focus-visible:ring-white/70 disabled:opacity-40';
  return (
    <div
      ref={stage}
      data-slot="crop"
      data-scale={view ? view.scale.toFixed(3) : undefined}
      data-moved={moved ? '' : undefined}
      onPointerDown={down}
      onPointerMove={move}
      onPointerUp={up}
      onPointerCancel={up}
      onDoubleClick={twice}
      className={cn('group/crop relative min-h-44 flex-1 touch-none overflow-hidden rounded-lg bg-black select-none', shown && (dragging ? 'cursor-grabbing' : 'cursor-grab'))}
    >
      {shown ? (
        <div
          className={cn('absolute top-0 left-0 origin-top-left overflow-hidden bg-white', smooth && 'transition-transform duration-150 ease-out', !view && 'invisible')}
          style={natural && view ? { width: natural[0], height: natural[1], transform: `translate(${view.x}px, ${view.y}px) scale(${view.scale})` } : undefined}
        >
          <img
            alt={`The place on page ${page}`}
            draggable={false}
            src={src}
            onLoad={(event) => setNatural([event.currentTarget.naturalWidth || 1, Math.max(1, (event.currentTarget.naturalHeight || 1) - label)])}
            onError={() => setFailed(true)}
            className="block max-w-none"
            style={{ marginTop: -label }}
          />
        </div>
      ) : (
        <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 p-6 text-center text-white/75" data-slot="no-crop">
          <ImageOff className="size-7 text-white/50" />
          <p className="text-sm font-medium text-white/90">{failed ? 'The crop could not be shown' : 'No crop of this place'}</p>
          <p className="max-w-md text-sm">{none}</p>
        </div>
      )}
      <span className="tabular pointer-events-none absolute top-2 left-2 rounded-md bg-black/65 px-2 py-1 text-xs font-medium text-white backdrop-blur" data-slot="crop-page">
        Page {page}
      </span>
      {shown && view && (
        <div
          className="tabular absolute right-2 bottom-2 flex items-center gap-0.5 rounded-md bg-black/65 p-0.5 text-xs text-white opacity-70 backdrop-blur transition-opacity group-hover/crop:opacity-100 focus-within:opacity-100"
          data-slot="crop-zoom"
        >
          <Tip text="Further away" keys="−">
            <button type="button" className={control} aria-label="Further away" disabled={view.scale <= whole * 1.001} onClick={() => zoomAt(1 / 1.4, null, true)}>
              <Minus className="size-3.5" />
            </button>
          </Tip>
          <span className="w-11 text-center" aria-label="How large the crop is drawn">
            {Math.round(view.scale * 100)}%
          </span>
          <Tip text="Closer" keys="+">
            <button type="button" className={control} aria-label="Closer" disabled={view.scale >= Math.max(CLOSEST, whole) * 0.999} onClick={() => zoomAt(1.4, null, true)}>
              <Plus className="size-3.5" />
            </button>
          </Tip>
          <Tip text="Back to the line" keys="0">
            <button
              type="button"
              className={cn(control, 'w-auto gap-1.5 px-2')}
              aria-label="Back to the line"

              disabled={!moved}
              onClick={() => {
                setSmooth(true);
                setMoved(null);
              }}
            >
              <ScanSearch className="size-3.5" />
              <span className="max-sm:hidden">The line</span>
            </button>
          </Tip>
        </div>
      )}
    </div>
  );
});
