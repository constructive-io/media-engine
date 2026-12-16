import { Button } from '@constructive-io/ui/button';
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from '@constructive-io/ui/popover';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@constructive-io/ui/select';
import { Spinner } from '@constructive-io/ui/spinner';
import { ToggleGroup, ToggleGroupItem } from '@constructive-io/ui/toggle-group';
import { useDrag } from '@use-gesture/react';
import { Check, ChevronDown, RotateCcw, ScanSearch, Trash2 } from 'lucide-react';
import {
  forwardRef,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
} from 'react';

import { Hud } from '../shared/Hud';
import type { Rect } from '../shared/Stage';
import { get } from '../shared/api';
import { cn } from '../shared/cn';
import { signed } from '../shared/time';
import { Dial } from './Dial';
import type { Box, Frame, Framing, Job, Key, KeyAsked, Look, Piece } from './types';

export type FrameBoxHandle = {
  /** Draw the window where it is `into` seconds into the piece. */
  at(into: number): void;
};

/** How a move gets from one framing to the next, in the page's words. */
const EASES: [string, string][] = [
  ['in-out', 'Gentle both ends'],
  ['linear', 'At one speed'],
  ['in', 'Slow to start'],
  ['out', 'Slow to stop'],
];

/** Where the whole picture sits in the short, in the page's words. */
const FITS: [string, string][] = [
  ['middle', 'In the middle'],
  ['top', 'At the top'],
  ['bottom', 'At the bottom'],
  ['content', 'Its content, as big as fits'],
  ['content-top', 'Its content, at the top'],
  ['content-bottom', 'Its content, at the bottom'],
];

/** The words the captions show `into` seconds into a piece. */
const captionAt = (captions: [number, number, string][], into: number): string => captions.find(([from, to]) => into >= from && into < to)?.[2] ?? '';

type Corner = 'nw' | 'ne' | 'sw' | 'se';
type Live = { box: Box; zoom: number; x: number; y: number };

/** What each thing a line can follow is called on the page, and what it means. */
export const FOLLOWS: Record<string, { label: string; help: string }> = {
  faces: {
    label: 'Let the render choose',
    help: 'It finds the faces and frames each shot when the short is made.',
  },
  group: {
    label: 'Everyone in the shot',
    help: 'The render keeps them all in frame when they fit.',
  },
  centre: {
    label: 'A window I set',
    help: 'Drag the window, or a corner of it.',
  },
  fit: {
    label: 'The whole picture',
    help: 'Shown whole, over a blur of itself.',
  },
  wide: {
    label: 'The whole picture',
    help: 'Shown whole, over a blur of itself.',
  },
};

const followed = (who: string | null | undefined): string =>
  who ? (FOLLOWS[who]?.label ?? `Follow ${who}`) : '';

/** The window where it is `into` seconds into a piece: between the two readings either side. */
function boxAt(boxes: [number, Box][], into: number): Box {
  if (into <= boxes[0][0]) return boxes[0][1];
  for (let n = 1; n < boxes.length; n += 1) {
    const [t1, b1] = boxes[n];
    if (into < t1) {
      const [t0, b0] = boxes[n - 1];
      const share = t1 > t0 ? (into - t0) / (t1 - t0) : 0;
      return b0.map((value, i) => value + (b1[i] - value) * share) as Box;
    }
  }
  return boxes[boxes.length - 1][1];
}

const clamp = (value: number, low: number, high: number): number =>
  Math.min(Math.max(value, low), Math.max(low, high));

/**
 * The short's window, drawn over the recording where the render puts it, and moved by hand.
 *
 * Where the window is drawn is never worked out here: the engine tells it (`frame.boxes`, read from the
 * render's own function), and while it is dragged the engine is asked where a window let go here would be
 * (`/api/window`), which is what is drawn. This only moves a rectangle about and sends it.
 */
export const FrameBox = forwardRef<
  FrameBoxHandle,
  {
    rect: Rect;
    piece: Piece;
    frame: Frame;
    cast: string[];
    follows: string[];
    zooms: [number, number];
    /** The piece is selected and stood on: the window can be moved. */
    editing: boolean;
    /** Where the piece's move ends is being set, not where it starts. */
    end: boolean;
    onEnd(end: boolean): void;
    /** The key at a word that is being framed, when one is chosen: the window is then that key's. */
    stop: Key | null;
    onKey(asked: KeyAsked): Promise<unknown>;
    /** How the short's captions look: they are drawn in the window, roughly, where the render puts them. */
    look: Look;
    /** The captions dragged up or down: where their middle is, as a share of the short's height. */
    onCaptions(at: number): Promise<unknown>;
    /** What the line says of itself beside its window: how its move goes, where the whole picture sits. */
    onSays(asked: { ease?: string | null; fit?: string | null }): Promise<unknown>;
    working: Job;
    onWorkOut(): void;
    /** Before the window is moved: stand at the moment being framed. */
    onGrab(): void;
    onFrame(asked: Framing): Promise<unknown>;
  }
>(function FrameBox(
  {
    rect,
    piece,
    frame,
    cast,
    follows,
    zooms,
    editing,
    end,
    onEnd,
    stop,
    onKey,
    look,
    onCaptions,
    onSays,
    working,
    onWorkOut,
    onGrab,
    onFrame,
  },
  ref
) {
  const element = useRef<HTMLDivElement>(null);
  /** The window being written now, and whether a newer one is waiting for that to settle. */
  const writing = useRef<Box | null>(null);
  const waiting = useRef(false);
  const committing = useRef<() => void>(() => undefined);
  const label = useRef<HTMLDivElement>(null);
  const [live, setLive] = useState<Live | null>(null);
  const [open, setOpen] = useState(false);
  const asking = useRef({
    sent: 0,
    shown: 0,
    busy: false,
    next: null as Box | null,
  });
  const candidate = useRef<Box | null>(null);
  const base = useRef<Box | null>(null);
  const settle = useRef<number | undefined>(undefined);
  const into = useRef(0);

  const rest = frame.rest!;
  const known = !!frame.boxes && !frame.whole;
  const fixed = !!frame.timed;
  // A key's window is dragged where the line's own window is set by hand; elsewhere the render finds it.
  const keyed = !!stop && stop.plain && known && (frame.follows ?? []).every((who) => who === 'centre');
  const can = editing && (stop ? keyed : !fixed);
  const caption = useRef<HTMLDivElement>(null);
  const [placing, setPlacing] = useState<number | null>(null);
  const captions = piece.text?.captions ?? [];
  const style = piece.text?.style ?? look.captions.style;

  /** The window as it stands, with nothing being dragged. */
  const standing = (): Box => {
    if (frame.whole) return [0, 0, 1, 1];
    if (!frame.boxes) return rest;
    if (editing && stop) return boxAt(frame.boxes, stop.at);
    if (editing && end && frame.ends) return frame.ends.box;
    return boxAt(frame.boxes, into.current);
  };
  const draw = (box: Box) => {
    const style = element.current?.style;
    if (!style) return;
    style.left = `${rect.left + box[0] * rect.width}px`;
    style.top = `${rect.top + box[1] * rect.height}px`;
    style.width = `${box[2] * rect.width}px`;
    style.height = `${box[3] * rect.height}px`;
    // The captions are sized by the short's width, which is the window's.
    style.setProperty('--short', `${box[2] * rect.width}px`);
    // Its tag sits in its corner, and is no part of it: what is pressed there does not move the window.
    if (label.current) {
      const wide = label.current.offsetWidth;
      label.current.style.left = `${Math.max(Math.min(rect.left + box[0] * rect.width + 8, rect.left + rect.width - wide - 8), 8)}px`;
      label.current.style.top = `${rect.top + box[1] * rect.height + 8}px`;
    }
  };
  useImperativeHandle(ref, () => ({
    at(seconds) {
      into.current = seconds;
      if (!live) draw(standing());
      if (caption.current) {
        const said = captionAt(captions, seconds);
        if (caption.current.dataset.said !== said) {
          caption.current.dataset.said = said;
          caption.current.firstElementChild!.textContent = said;
          caption.current.style.visibility = said ? 'visible' : 'hidden';
        }
      }
    },
  }));
  useEffect(() => draw(live ? live.box : standing()));
  // Another piece: whatever was being dragged is over.
  useEffect(() => {
    setLive(null);
    candidate.current = null;
    writing.current = null;
    waiting.current = false;
  }, [piece.line]);
  // The script changed under this one. What was written, or was only being looked at, gives way to what the
  // script says now; a window moved again since it was sent is a newer gesture, and stays until it is written.
  useEffect(() => {
    if (candidate.current && candidate.current !== writing.current) return;
    setLive(null);
    candidate.current = null;
  }, [frame]);

  /** Ask the engine where a window let go at `box` would be, and draw that; one question at a time. */
  const ask = (box: Box) => {
    candidate.current = box;
    const state = asking.current;
    if (state.busy) {
      state.next = box;
      return;
    }
    state.busy = true;
    const mine = ++state.sent;
    get<Live>('/api/window', {
      line: piece.line,
      box: box.map((value) => value.toFixed(6)).join(','),
    })
      .then((told) => {
        if (mine > state.shown && candidate.current) {
          state.shown = mine;
          setLive(told);
        }
      })
      .catch(() => undefined)
      .finally(() => {
        state.busy = false;
        const next = state.next;
        state.next = null;
        if (next && candidate.current) ask(next);
      });
  };
  /** Write the window where it was let go. One write at a time: a window moved again while one is being
   *  written is written after it, and is not cleared when the first one settles. */
  const commit = () => {
    const box = candidate.current;
    if (!box) return;
    if (writing.current) {
      waiting.current = true;
      return;
    }
    writing.current = box;
    void (stop ? onKey({ box }) : onFrame({ box, end: end && known })).finally(() => {
      writing.current = null;
      if (candidate.current === box || !candidate.current) {
        candidate.current = null;
        waiting.current = false;
        setLive(null);
      } else if (waiting.current) {
        waiting.current = false;
        committing.current();
      }
    });
  };
  committing.current = commit;
  const grab = () => {
    window.clearTimeout(settle.current);
    if (!candidate.current) onGrab();
    // A window the render would choose, or the whole picture, starts from the window at rest.
    base.current = candidate.current ?? (known ? standing() : rest);
  };
  const shape = rest[3] / rest[2];
  const sized = (box: Box, width: number): Box => {
    const w = clamp(width, rest[2] / zooms[1], rest[2] / zooms[0]);
    const h = w * shape;
    const cx = box[0] + box[2] / 2;
    const cy = box[1] + box[3] / 2;
    return [clamp(cx - w / 2, 0, 1 - w), clamp(cy - h / 2, 0, 1 - h), w, h];
  };

  const moved = useDrag(
    ({ movement: [dx, dy], first, last, tap, event }) => {
      if (!can || tap) return;
      if (first) {
        event.preventDefault();
        grab();
      }
      const from = base.current!;
      ask([
        clamp(from[0] + dx / rect.width, 0, 1 - from[2]),
        clamp(from[1] + dy / rect.height, 0, 1 - from[3]),
        from[2],
        from[3],
      ]);
      if (last) commit();
    },
    { filterTaps: true, pointer: { keys: false } },
  );
  const cornered = useDrag(
    ({ args: [corner], movement: [dx], first, last, event }) => {
      if (!can) return;
      event.stopPropagation();
      if (first) grab();
      const from = base.current!;
      const [east, south] = [
        (corner as Corner).includes('e'),
        (corner as Corner).includes('s'),
      ];
      // The corner across from the one held stays where it is.
      const ax = east ? from[0] : from[0] + from[2];
      const ay = south ? from[1] : from[1] + from[3];
      const room = Math.min(east ? 1 - ax : ax, (south ? 1 - ay : ay) / shape);
      const w = clamp(
        from[2] + ((east ? 1 : -1) * dx) / rect.width,
        rest[2] / zooms[1],
        Math.min(rest[2] / zooms[0], room)
      );
      const h = w * shape;
      ask([east ? ax : ax - w, south ? ay : ay - h, w, h]);
      if (last) commit();
    },
    { pointer: { keys: false } },
  );
  /** A change made in steps (the wheel, the keys): shown at once, written when the steps stop. */
  const step = (change: (from: Box) => Box) => {
    if (!can) return;
    grab();
    ask(change(base.current!));
    settle.current = window.setTimeout(commit, 450);
  };
  // The wheel zooms the window, and must not scroll the page: so it is listened to here, not through React.
  const stepped = useRef(step);
  stepped.current = step;
  useEffect(() => {
    const box = element.current!;
    const wheel = (event: WheelEvent) => {
      if (!can) return;
      event.preventDefault();
      stepped.current((from) =>
        sized(from, from[2] * Math.exp(event.deltaY * 0.002))
      );
    };
    box.addEventListener('wheel', wheel, { passive: false });
    return () => box.removeEventListener('wheel', wheel);
  });
  useEffect(() => () => window.clearTimeout(settle.current), []);

  const placed = useDrag(
    ({ movement: [, dy], first, last, memo, event }) => {
      event.stopPropagation();
      const tall = element.current?.offsetHeight ?? 0;
      if (!tall) return memo;
      const from = (first ? look.captions.place : (memo as number)) ?? look.captions.place;
      const at = Math.round(clamp(from + dy / tall, 0.05, 0.95) * 100) / 100;
      setPlacing(last ? null : at);
      if (last && at !== look.captions.place) void onCaptions(at);
      return from;
    },
    { axis: 'y', pointer: { keys: false } },
  );
  const tag = stop
    ? `At “${piece.text?.words.find((word) => word.word >= stop.word && word.count > 0)?.shown || 'the end'}” · ${signed(stop.zoom ?? frame.zoom?.[0] ?? 1)}×`
    : frame.chooses
    ? `The render will choose (${frame.chooses === 'faces' ? 'faces' : frame.chooses === 'group' ? 'everyone' : frame.chooses})`
    : frame.whole
      ? 'The whole picture'
      : `Window · ${signed(frame.zoom![0])}×${frame.pan ? (end ? ' · where it ends' : ' · where it starts') : ''}`;
  const above = (live?.box ?? standing())[1] * rect.height + rect.top > 40;

  return (
    <>
      <div
        ref={element}
        {...(can ? moved() : {})}
        tabIndex={editing ? 0 : -1}
        role="group"
        aria-label={`The short's window on line ${piece.line}: ${tag}. Arrow keys move it, plus and minus zoom it.`}
        data-slot="frame-box"
        data-known={known ? '' : undefined}
        onDoubleClick={() => can && !stop && frame.said && void onFrame({ reset: true })}
        onKeyDown={(event) => {
          if (!can || event.target !== event.currentTarget) return;
          const by = event.shiftKey ? 0.05 : 0.01;
          const moves: Record<string, [number, number]> = {
            ArrowLeft: [-by, 0],
            ArrowRight: [by, 0],
            ArrowUp: [0, -by],
            ArrowDown: [0, by],
          };
          if (moves[event.key]) {
            const [dx, dy] = moves[event.key];
            step((from) => [
              clamp(from[0] + dx, 0, 1 - from[2]),
              clamp(from[1] + dy, 0, 1 - from[3]),
              from[2],
              from[3],
            ]);
          } else if (event.key === '+' || event.key === '=')
            step((from) => sized(from, from[2] / 1.05));
          else if (event.key === '-' || event.key === '_')
            step((from) => sized(from, from[2] * 1.05));
          else return;
          event.preventDefault();
          event.stopPropagation();
        }}
        className={cn(
          'absolute z-10 touch-none rounded-[2px] border-2 border-white outline-none',
          known || live ? 'shadow-[0_0_0_4000px_rgb(0_0_0/0.5)]' : 'border-dashed border-white/80 shadow-[0_0_0_4000px_rgb(0_0_0/0.25)]',
          can ? 'cursor-move focus-visible:border-primary' : 'pointer-events-none border',
          editing && fixed && 'pointer-events-auto',
        )}
      >
        {can &&
          (['nw', 'ne', 'sw', 'se'] as Corner[]).map((corner) => {
            const bound = cornered(corner);
            return (
              <div
                key={corner}
                {...bound}
                onPointerDown={(event) => {
                  event.stopPropagation();
                  bound.onPointerDown?.(event);
                }}
                data-corner={corner}
                className={cn(
                  'absolute z-10 size-3.5 touch-none rounded-full border-2 border-white bg-primary shadow',
                  corner.includes('n') ? '-top-2' : '-bottom-2',
                  corner.includes('w') ? '-left-2' : '-right-2',
                  corner === 'nw' || corner === 'se' ? 'cursor-nwse-resize' : 'cursor-nesw-resize',
                )}
              />
            );
          })}
        {live && (
          <Hud
            className={cn(
              'left-0',
              above ? 'bottom-full mb-2' : 'top-full mt-2'
            )}
          >
            zoom {signed(live.zoom)}× · offset {signed(live.x)},{' '}
            {signed(live.y)}
            {stop ? ' · from this word' : end && known ? ' · where it ends' : ''}
          </Hud>
        )}
        {style !== 'off' && captions.length > 0 && !frame.whole && (
          <div
            ref={caption}
            {...(editing ? placed() : {})}
            onPointerDown={(event) => {
              if (!editing) return;
              event.stopPropagation();
              placed().onPointerDown?.(event);
            }}
            data-slot="caption-ghost"
            data-style={style}
            className={cn('absolute inset-x-0 z-10 flex -translate-y-1/2 touch-none justify-center px-[4%] text-center', editing ? 'pointer-events-auto cursor-ns-resize' : 'pointer-events-none')}
            style={{ top: `${(placing ?? look.captions.place) * 100}%`, visibility: captionAt(captions, into.current) ? 'visible' : 'hidden' }}
          >
            <span
              className={cn(
                'max-w-full leading-tight font-extrabold break-words',
                look.captions.upper && 'uppercase',
                style === 'card' && 'rounded-[0.15em] px-[0.35em] py-[0.12em]',
                style !== 'card' && '[text-shadow:0_0_0.12em_#000,0_0.06em_0.18em_#000]',
              )}
              style={{
                fontSize: `max(9px, calc(var(--short) * ${(look.captions.size ? look.captions.size / (frame.size?.[0] ?? 1080) : { pop: 0.075, lines: 0.048, card: 0.1, chip: 0.093 }[style] ?? 0.075).toFixed(4)}))`,
                color: look.captions.colour ?? (style === 'card' ? '#111111' : '#ffffff'),
                background: style === 'card' ? (look.captions.box ?? '#ffffff') : undefined,
                boxShadow: style === 'card' ? `0.18em 0.18em 0 ${look.captions.highlight ?? '#ffd400'}` : undefined,
              }}
            >
              {captionAt(captions, into.current)}
            </span>
            {placing != null && <Hud className="top-full left-1/2 mt-1 -translate-x-1/2">captions {Math.round(placing * 100)}% down</Hud>}
          </div>
        )}
      </div>
      {editing && !live && (
        <div ref={label} className="absolute z-20 flex" data-slot="frame-label">
          <Popover open={open} onOpenChange={setOpen}>
            <PopoverTrigger
              render={
                <button
                  type="button"
                  data-slot="frame-tag"
                  className="flex cursor-pointer items-center gap-1 rounded-md bg-black/70 px-2 py-1 text-xs font-medium whitespace-nowrap text-white outline-none hover:bg-black/85 focus-visible:ring-2 focus-visible:ring-ring"
                />
              }
            >
              <span className="truncate">{tag}</span>
              <ChevronDown className="size-3 shrink-0" />
            </PopoverTrigger>
            <PopoverContent
              align="start"
              className="flex w-80 flex-col gap-3 p-3"
              data-slot="frame-popover"
            >
              {stop && (
                <div className="flex flex-col gap-3" data-slot="key-panel">
                  <div className="text-xs font-medium text-muted-foreground">The framing changes as this word is said</div>
                  {stop.plain ? (
                    <>
                      <Dial label="Zoom" wide="w-12" unit="×" min={zooms[0]} max={Math.max(4, Math.ceil(stop.zoom ?? 1))} step={0.05} value={stop.zoom ?? frame.zoom?.[0] ?? 1} slot="key-zoom" onSet={(zoom) => void onKey({ zoom })} />
                      {stop.kind === 'key' && (
                        <ToggleGroup variant="outline" size="sm" value={[stop.ease === 'hold' ? 'hold' : 'glide']} onValueChange={(values: string[]) => values[0] && void onKey({ ease: values[0] === 'hold' ? 'hold' : 'in-out' })}>
                          <ToggleGroupItem value="glide" className="flex-1">
                            Glide to it
                          </ToggleGroupItem>
                          <ToggleGroupItem value="hold" className="flex-1">
                            Jump to it
                          </ToggleGroupItem>
                        </ToggleGroup>
                      )}
                      <label className="flex items-center gap-3 text-sm">
                        <span className="w-12 shrink-0">Cut to</span>
                        <Select value={stop.follow ?? 'same'} onValueChange={(value) => void onKey({ follow: value === 'same' ? null : (value as string) })}>
                          <SelectTrigger size="sm" className="min-w-0 flex-1" aria-label="Who the window cuts to at this word">
                            <SelectValue>{(value: string) => (value === 'same' ? 'Nobody new' : followed(value))}</SelectValue>
                          </SelectTrigger>
                          <SelectContent>
                            <SelectItem value="same">Nobody new</SelectItem>
                            {[...follows, ...cast].map((who) => (
                              <SelectItem key={who} value={who}>
                                {followed(who)}
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      </label>
                      <p className="text-xs text-muted-foreground">
                        {keyed
                          ? 'Drag the window, or a corner of it, to where the picture should be from this word on. Drag its mark along the words to move it.'
                          : 'The render frames this line itself, so the zoom is on top of what it finds. To place the window by hand here, set the line’s own window by hand first.'}
                      </p>
                    </>
                  ) : (
                    <p className="text-xs text-muted-foreground">This one is written as a frame with a move or a size of its own. It plays as shown; it can be moved along the words or taken away here, and changed in the script.</p>
                  )}
                  <Button variant="ghost" size="sm" className="self-start text-muted-foreground hover:text-destructive" onClick={() => { setOpen(false); void onKey({ remove: true }); }} data-slot="key-remove">
                    <Trash2 />
                    Take this change away
                  </Button>
                </div>
              )}
              {!stop && (
              <>
              <div className="flex flex-col gap-0.5">
                <div className="px-2 text-xs font-medium text-muted-foreground">
                  What the window follows
                </div>
                {[...follows, ...cast].map((who) => {
                  const on =
                    frame.follow === who ||
                    (who === 'fit' && frame.follow === 'wide');
                  return (
                    <button
                      key={who}
                      type="button"
                      disabled={fixed}
                      onClick={() => {
                        setOpen(false);
                        if (!on) void onFrame({ follow: who });
                      }}
                      className="flex items-start gap-2 rounded-md px-2 py-1.5 text-left text-sm outline-none hover:bg-accent focus-visible:bg-accent disabled:opacity-50"
                    >
                      <Check
                        className={cn(
                          'mt-0.5 size-4 shrink-0',
                          on ? 'text-primary' : 'invisible'
                        )}
                      />
                      <span>
                        {followed(who)}
                        <span className="block text-xs text-muted-foreground">
                          {FOLLOWS[who]?.help ??
                            'The render finds their face and stays on them.'}
                        </span>
                      </span>
                    </button>
                  );
                })}
              </div>
              {known && frame.follow === 'centre' && !fixed && (
                <div className="flex flex-col gap-1.5 border-t pt-3">
                  <div className="text-xs font-medium text-muted-foreground">
                    A move through the piece
                  </div>
                  <ToggleGroup
                    variant="outline"
                    size="sm"
                    value={[end ? 'end' : 'start']}
                    onValueChange={(values: string[]) =>
                      values[0] && onEnd(values[0] === 'end')
                    }
                  >
                    <ToggleGroupItem value="start" className="flex-1">
                      Where it starts
                    </ToggleGroupItem>
                    <ToggleGroupItem value="end" className="flex-1">
                      Where it ends
                    </ToggleGroupItem>
                  </ToggleGroup>
                  <p className="text-xs text-muted-foreground">
                    Set the window at each end and it moves from one to the
                    other while the piece plays.
                  </p>
                  {frame.pan && (
                    <div className="flex items-center gap-2">
                      <Select value={piece.text?.says.ease ?? 'in-out'} onValueChange={(value) => void onSays({ ease: value === 'in-out' ? null : (value as string) })}>
                        <SelectTrigger size="sm" className="min-w-0 flex-1" aria-label="How the move goes" data-slot="ease">
                          <SelectValue>{(value: string) => EASES.find((one) => one[0] === value)?.[1] ?? value}</SelectValue>
                        </SelectTrigger>
                        <SelectContent>
                          {EASES.map(([value, said]) => (
                            <SelectItem key={value} value={value}>
                              {said}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => {
                          setOpen(false);
                          onEnd(false);
                          void onFrame({ pan: false });
                        }}
                      >
                        Take the move away
                      </Button>
                    </div>
                  )}
                </div>
              )}
              {frame.whole && (
                <label className="flex items-center gap-2 border-t pt-3 text-sm">
                  <span className="shrink-0 text-xs font-medium text-muted-foreground">Where it sits</span>
                  <Select value={piece.says.fit ?? 'default'} onValueChange={(value) => void onSays({ fit: value === 'default' ? null : (value as string) })}>
                    <SelectTrigger size="sm" className="min-w-0 flex-1" aria-label="Where the whole picture sits" data-slot="fit">
                      <SelectValue>{(value: string) => (value === 'default' ? 'As the short says' : (FITS.find((one) => one[0] === value)?.[1] ?? value))}</SelectValue>
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="default">As the short says</SelectItem>
                      {FITS.map(([value, said]) => (
                        <SelectItem key={value} value={value}>
                          {said}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </label>
              )}
              {frame.chooses && frame.chooses !== 'group' && (
                <div className="flex flex-col gap-1.5 border-t pt-3">
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={working.state === 'running'}
                    onClick={onWorkOut}
                  >
                    {working.state === 'running' ? <Spinner /> : <ScanSearch />}
                    Work out the framing
                  </Button>
                  <p className="text-xs text-muted-foreground">
                    {working.state === 'running'
                      ? `Looking through the recordings: ${working.said ?? ''}`
                      : 'Looks through the recordings now and writes each shot’s window into the script, so it can be seen and moved here. Or drag the window to set it yourself.'}
                  </p>
                </div>
              )}
              {(fixed || frame.inline) && (
                <p className="border-t pt-3 text-xs text-muted-foreground">
                  {fixed
                    ? 'This line’s framing is written as keys at times of their own. The window shows them as it plays; change them in the script, or reset the line first.'
                    : 'The framing also changes at some of this line’s words: the marks on the bar under the picture. Click one to set it.'}
                </p>
              )}
              {frame.said && frame.chooses !== 'faces' && (
                <Button
                  variant="ghost"
                  size="sm"
                  className="self-start"
                  onClick={() => {
                    setOpen(false);
                    onEnd(false);
                    void onFrame({ reset: true });
                  }}
                >
                  <RotateCcw />
                  Reset to the render’s choice
                </Button>
              )}
              </>
              )}
            </PopoverContent>
          </Popover>
        </div>
      )}
    </>
  );
});
