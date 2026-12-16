import { Alert, AlertDescription } from '@constructive-io/ui/alert';
import { Button } from '@constructive-io/ui/button';
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogPanel, DialogPopup, DialogTitle } from '@constructive-io/ui/dialog';
import { Popover, PopoverContent, PopoverTrigger } from '@constructive-io/ui/popover';
import { Spinner } from '@constructive-io/ui/spinner';
import { Clapperboard, ClipboardCopy, ListOrdered, MonitorPlay, Pause, Play, TriangleAlert, Undo2 } from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';

import { Failed, Frame, Loading } from '../shared/Frame';
import { Keys } from '../shared/Keys';
import { Stage } from '../shared/Stage';
import { Strip, type StripHandle } from '../shared/Strip';
import { Tip } from '../shared/Tip';
import { get, post, said } from '../shared/api';
import { cn } from '../shared/cn';
import { held, keyName, overlaid, typing } from '../shared/pressed';
import { NotesList, type NoteAsked, type NoteTold } from '../shared/notes';
import { type Clip, SequencePlayer } from '../shared/player';
import { clock, short } from '../shared/time';
import { refused, resultToast, say } from '../shared/toasts';
import { count } from '../shared/words';
import { FrameBox, type FrameBoxHandle } from './FrameBox';
import { Selected } from './Selected';
import type { Cut, Framing, Job, Piece } from './types';

const KEYS = [
  {
    title: 'Playing',
    keys: [
      { keys: ['Space'], does: 'Play or pause' },
      { keys: ['←', '→'], does: 'The piece before, the piece after' },
      { keys: ['Home', 'End'], does: 'The first piece, the last' },
      { keys: ['Esc'], does: 'Let go of the piece' },
    ],
  },
  {
    title: 'The piece chosen',
    keys: [
      { keys: ['Delete'], does: 'Drop it (it can be brought back)' },
      { keys: ['Alt', '←'], does: 'Move it earlier' },
      { keys: ['Alt', '→'], does: 'Move it later' },
      { keys: ['I'], does: 'A note’s stretch starts here' },
      { keys: ['O'], does: 'A note’s stretch ends here' },
    ],
  },
  {
    title: 'Its window, once it has the focus',
    keys: [
      { keys: ['←', '↑', '↓', '→'], does: 'Move the window' },
      { keys: ['+', '−'], does: 'Zoom in, zoom out' },
      { keys: ['Shift'], does: 'With an arrow: move further' },
    ],
  },
  {
    title: 'Everything',
    keys: [
      { keys: ['⌘ / Ctrl', 'Z'], does: 'Undo the last change' },
      { keys: ['?'], does: 'These keys' },
    ],
  },
];

/** What is kept where, in the words the notes are listed with. */
const SCOPES: Record<string, string> = { cut: 'this cut only', footage: 'this footage, always' };

const clipOf = (piece: Piece): Clip => ({ id: piece.line, file: piece.file, from: piece.a - piece.offset, to: piece.plays_to - piece.offset, why: piece.why_not });
const length = (piece: Piece): number => piece.plays_to - piece.a;

export function App() {
  const [cut, setCut] = useState<Cut | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const [end, setEnd] = useState(false);
  const [mark, setMark] = useState<{ a: number | null; b: number | null } | null>(null);
  const [last, setLast] = useState<{ line: number; about: string } | null>(null);
  const [saved, setSaved] = useState<number | null>(null);
  const [keys, setKeys] = useState(false);
  const [script, setScript] = useState(false);
  const [watching, setWatching] = useState(false);

  const player = useMemo(() => new SequencePlayer((file) => `/media?i=${file}`), []);
  useSyncExternalStore(player.subscribe, player.snapshot);
  const strip = useRef<StripHandle>(null);
  const box = useRef<FrameBoxHandle>(null);
  const time = useRef<HTMLSpanElement>(null);
  // What the handlers that outlive a render read: the cut and the piece chosen, as they are now.
  const now = useRef<{ cut: Cut | null; selected: number | null }>({ cut: null, selected: null });
  const flash = useRef<number | undefined>(undefined);

  const live = useMemo(() => (cut ? cut.pieces.filter((piece) => !piece.dropped) : []), [cut]);
  const dropped = useMemo(() => (cut ? cut.pieces.filter((piece) => piece.dropped) : []), [cut]);
  const piece = live.find((one) => one.line === selected) ?? null;
  const shown = live.find((one) => one.line === player.clips[player.cur]?.id) ?? null;

  const choose = useCallback((line: number | null) => {
    now.current.selected = line;
    setSelected(line);
    setEnd(false);
    setMark(null);
  }, []);

  /** Take what the engine says the cut is now. `pick` is the piece to be on, when the change moved it. */
  const take = useCallback(
    (next: Cut, pick?: number | null) => {
      const before = now.current.cut;
      const changed = !before || before.rev !== next.rev;
      const playing = next.pieces.filter((one) => !one.dropped);
      let line = pick !== undefined ? pick : now.current.selected;
      if (line != null && !playing.some((one) => one.line === line)) line = null;
      now.current.cut = next;
      setCut(next);
      setProblem(null);
      if (line !== now.current.selected) choose(line);
      // A stretch marked for a note was marked in the script as it was: the piece may not hold it now.
      else if (changed) setMark(null);
      const on = player.clips[player.cur]?.id;
      if (changed) player.pause();
      player.setClips(playing.map(clipOf));
      // The script is another script now: stand at the start of the piece chosen, or where the player was.
      if (changed) {
        const stand = line ?? (playing.some((one) => one.line === on) ? on : playing[0]?.line);
        if (stand != null) player.stand(stand);
      }
    },
    [player, choose],
  );

  const load = useCallback(async () => {
    try {
      take(await get<Cut>('/api/cut'));
    } catch (error) {
      setProblem(said(error));
    }
  }, [take]);

  /** Ask the engine to change something, and take the cut it answers with. What it refuses is said. */
  const act = useCallback(
    async (path: string, body: object, done?: { line?: (answer: Cut) => number | null | undefined; about?: string; quiet?: boolean }): Promise<Cut | null> => {
      try {
        const answer = await post<Cut>(path, { rev: now.current.cut?.rev, ...body });
        take(answer, done?.line?.(answer));
        const line = now.current.selected;
        if (line != null && done?.about) setLast({ line, about: done.about });
        if (line != null && !done?.quiet) {
          setSaved(line);
          window.clearTimeout(flash.current);
          flash.current = window.setTimeout(() => setSaved(null), 1600);
        }
        return answer;
      } catch (error) {
        refused(error);
        await load();
        return null;
      }
    },
    [take, load],
  );

  // The script may be changed in an editor while the page is open, and jobs run beside it: asked every moment or two.
  useEffect(() => {
    let stopped = false;
    let timer = 0;
    const poll = async () => {
      try {
        const told = await get<{ rev: string; render: Job; working: Job }>('/api/rev');
        const have = now.current.cut;
        if (stopped) return;
        const finished = have?.working.state === 'running' && told.working.state !== 'running';
        if (finished) {
          if (told.working.state === 'failed')
            say.error({
              message: 'The framing could not be worked out',
              description: told.working.said,
            });
          else
            say.success({
              message: 'The framing was worked out',
              description: told.working.said,
            });
        }
        if (have && (told.rev !== have.rev || finished)) await load();
        else if (have && JSON.stringify([have.render, have.working]) !== JSON.stringify([told.render, told.working])) {
          now.current.cut = { ...have, render: told.render, working: told.working };
          setCut(now.current.cut);
        }
      } catch {
        /* the engine was stopped: the page stays as it is */
      }
      if (!stopped) timer = window.setTimeout(poll, 1500);
    };
    void load().then(poll);
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, [load]);

  // Every frame: the time, the playhead on the strip, and the window where it is now.
  useEffect(() => {
    player.onTick = (at) => {
      const have = now.current.cut;
      if (!have) return;
      const on = at ? have.pieces.find((one) => one.line === at.clip.id && !one.dropped) : null;
      const into = on && at ? Math.min(Math.max(at.into, 0), length(on)) : 0;
      if (time.current) time.current.textContent = `${short(on ? (on.at ?? 0) + into : 0)} / ${short(have.seconds)}`;
      strip.current?.head(on ? on.line : null, on ? into / Math.max(length(on), 0.001) : 0);
      box.current?.at(into);
    };
    // The piece chosen goes along with what is playing.
    player.onEnter = (clip) => {
      if (player.playing && now.current.selected != null && now.current.selected !== clip.id) choose(clip.id);
    };
    return () => {
      player.onTick = null;
      player.onEnter = null;
    };
  }, [player, choose]);

  const select = useCallback(
    (line: number) => {
      choose(line);
      player.stand(line);
    },
    [choose, player],
  );
  const toggle = () => (player.playing ? player.pause() : player.play(player.cur < 0 && selected != null ? { id: selected } : undefined));

  const trim = (line: number, edge: 'start' | 'end', by: number, done: boolean): string => {
    const on = live.find((one) => one.line === line);
    if (!on) return '';
    if (now.current.selected !== line) choose(line);
    const longest = player.duration(on.file);
    const round = (value: number) => Math.round(value * 1000) / 1000;
    const a = edge === 'start' ? round(Math.min(Math.max(on.a + by, 0), on.b - 0.05)) : on.a;
    const b = edge === 'end' ? round(Math.min(Math.max(on.b + by, on.a + 0.05), longest == null ? Infinity : longest + on.offset)) : on.b;
    // The picture under the edge: the first frame it would play, or the last.
    player.scrub(line, (edge === 'start' ? a : b - 0.04) - on.offset);
    if (done) {
      if (edge === 'start' ? a !== on.a : b !== on.b) void act('/api/trim', { line, ...(edge === 'start' ? { a } : { b }) }, { about: 'span' });
      else player.stand(line);
    }
    return `in ${clock(a)} · out ${clock(b)} · ${(b - a).toFixed(2)} s`;
  };
  const move = (line: number, to: number) => void act('/api/move', { line, to }, { line: (answer) => answer.line, about: 'order' });
  const restore = (line: number) => void act('/api/restore', { line }, { line: () => line });
  /** A piece dropped stays in the script as a comment: it is said, with the way back. */
  const drop = async (line: number) => {
    const was = live.find((one) => one.line === line);
    const answer = await act('/api/drop', { line }, { line: () => null });
    if (!answer || !was) return;
    // The script's lines keep their numbers when one is commented out: the same line brings it back.
    const there = answer.pieces.find((one) => one.dropped && one.line === line);
    resultToast({
      message: `Dropped ${was.who}`,
      description: `“${was.words}” is out of the cut, and kept in the script as a comment.`,
      undo: there ? () => restore(line) : undefined,
    });
  };
  const frame = (asked: Framing) => (selected == null ? Promise.resolve(null) : act('/api/frame', { line: selected, ...asked }, { about: 'frame' }));
  const workOut = () => void act('/api/work-out', {}, { quiet: true });
  const undo = () => void act('/api/undo', {}, { quiet: true });

  const setMarkAt = (which: 'in' | 'out' | 'clear') => {
    if (which === 'clear') return setMark(null);
    const at = player.now();
    if (!piece || !at || at.clip.id !== piece.line) return void say.info({ message: 'Play or stop inside this piece first' });
    const t = Math.round(Math.min(Math.max(piece.a + at.into, piece.a), piece.b) * 1000) / 1000;
    const next = { a: mark?.a ?? null, b: mark?.b ?? null, [which === 'in' ? 'a' : 'b']: t };
    if (next.a != null && next.b != null && next.b < next.a) [next.a, next.b] = [next.b, next.a];
    setMark(next);
  };
  const keep = async (note: NoteAsked): Promise<boolean> => {
    if (!piece) return false;
    const body = { line: piece.line, scope: note.scope, thumb: note.thumb, text: note.text, decision: note.about, whole: note.whole };
    const answer = await act('/api/note', mark?.a != null && mark.b != null ? { ...body, when: [mark.a, mark.b] } : body, { quiet: true });
    if (answer)
      say.success({
        message: 'Noted',
        description: `Written in ${(answer.written ?? []).join(', ')}`,
      });
    return !!answer;
  };
  const takeBack = (note: NoteTold) => void act('/api/withdraw', { id: note.id, scope: note.scope, file: note.number }, { quiet: true });

  // The keys. What is typed into a field is the field's.
  const handlers = useRef({ toggle, select, drop, move, undo, setMarkAt });
  handlers.current = { toggle, select, drop, move, undo, setMarkAt };
  useEffect(() => {
    const pressed = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement;
      if (typing(target)) return;
      const on = now.current;
      const playing = on.cut ? on.cut.pieces.filter((one) => !one.dropped) : [];
      const at = playing.findIndex((one) => one.line === on.selected);
      const h = handlers.current;
      const key = keyName(event);
      if ((event.metaKey || event.ctrlKey) && key === 'z' && !event.shiftKey) {
        event.preventDefault();
        return h.undo();
      }
      if (event.metaKey || event.ctrlKey) return;
      // A card, a menu or the list of keys is open: the keys are its own.
      if (overlaid()) return;
      if (key === '?') return setKeys(true);
      if (key === ' ' && !held(event)) {
        event.preventDefault();
        h.toggle();
      } else if (key === 'ArrowRight' || key === 'ArrowLeft') {
        // On the window, the arrows are the window's (FrameBox stops them before they get here).
        event.preventDefault();
        const by = key === 'ArrowRight' ? 1 : -1;
        if (event.altKey) {
          if (at >= 0 && playing[at + by]) h.move(playing[at].line, at + by);
        } else {
          const to = playing[at < 0 ? (by > 0 ? 0 : playing.length - 1) : at + by];
          if (to) h.select(to.line);
        }
      } else if ((key === 'Home' || key === 'End') && playing.length) {
        event.preventDefault();
        h.select(playing[key === 'Home' ? 0 : playing.length - 1].line);
      } else if ((key === 'Delete' || key === 'Backspace') && at >= 0) {
        event.preventDefault();
        void h.drop(playing[at].line);
      } else if (key === 'Escape' && on.selected != null) choose(null);
      else if (key === 'i') h.setMarkAt('in');
      else if (key === 'o') h.setMarkAt('out');
    };
    window.addEventListener('keydown', pressed);
    return () => window.removeEventListener('keydown', pressed);
  }, [choose]);

  useEffect(() => {
    if (cut) document.title = cut.script;
  }, [cut]);

  // The preview is shown when it is made, to whoever asked for it here.
  const asked = useRef(false);
  const madeState = cut?.render.state;
  useEffect(() => {
    if (!asked.current || !madeState || madeState === 'running') return;
    asked.current = false;
    if (madeState === 'done') setWatching(true);
    else if (madeState === 'failed')
      say.error({
        message: 'The preview could not be made',
        description: now.current.cut?.render.said,
      });
  }, [madeState]);

  if (!cut) return <Frame title="Cut">{problem ? <Failed>{problem}</Failed> : <Loading>Reading the script</Loading>}</Frame>;

  const summary = [count(live.length, 'piece'), short(cut.seconds), cut.aspect, dropped.length ? `${dropped.length} dropped` : null].filter(Boolean).join(' · ');
  const stretch =
    mark?.a != null && mark.b != null
      ? { said: `${clock(mark.a)} – ${clock(mark.b)}`, marked: true }
      : mark
        ? { said: `${clock(mark.a ?? mark.b)} on: mark the other end`, marked: true }
        : { said: 'the whole piece', marked: false };
  const making = cut.render;
  const render = () => {
    asked.current = true;
    void act('/api/render', {}, { quiet: true });
  };
  const command = cut.command.replace(' --preview', '');
  const copy = async (text: string, what: string) => {
    try {
      await navigator.clipboard.writeText(text);
      say.success({ message: `${what}: copied`, description: text });
    } catch {
      say.info({ message: what, description: text });
    }
  };

  const actions = (
    <>
      <Tip text={cut.undo ? `Undo: ${cut.undo}` : 'Nothing to undo'} keys="⌘Z" side="bottom">
        <Button variant="ghost" size="icon-sm" aria-label={cut.undo ? `Undo: ${cut.undo}` : 'Undo'} disabled={!cut.undo} onClick={undo} data-slot="undo">
          <Undo2 />
        </Button>
      </Tip>
      <Popover open={script} onOpenChange={setScript}>
        <Tip text="Every line of the script, in order, with what was dropped" side="bottom">
          <PopoverTrigger asChild>
            <Button variant="outline" size="sm" aria-label="The script, line by line" data-slot="script-toggle">
              <ListOrdered />
              <span className="max-md:hidden">Script</span>
            </Button>
          </PopoverTrigger>
        </Tip>
        <PopoverContent align="end" className="flex max-h-[70vh] w-[32rem] max-w-[calc(100vw-1.5rem)] flex-col gap-3 overflow-y-auto p-3">
          <div className="flex items-baseline justify-between gap-3">
            <h2 className="text-sm font-semibold">The script, line by line</h2>
            <span className="truncate text-xs text-muted-foreground">notes as {cut.by.replace(/^person:/, '')}</span>
          </div>
          <ul className="flex flex-col divide-y rounded-lg border" data-slot="script">
            {cut.pieces.map((one) => (
              <li key={one.line}>
                <button
                  type="button"
                  disabled={one.dropped}
                  onClick={() => {
                    select(one.line);
                    setScript(false);
                  }}
                  className={cn(
                    'flex w-full items-baseline gap-3 px-3 py-2 text-left text-sm outline-none hover:bg-muted/60 focus-visible:bg-muted/60',
                    one.line === selected && 'bg-primary/10',
                    one.dropped && 'text-muted-foreground line-through',
                  )}
                >
                  <span className="tabular w-10 shrink-0 text-xs text-muted-foreground">{one.at == null ? '' : short(one.at)}</span>
                  <span className="w-16 shrink-0 truncate font-medium">{one.who}</span>
                  <span className="min-w-0 flex-1">{one.words}</span>
                  <span className="tabular shrink-0 text-xs text-muted-foreground">
                    {clock(one.a)} – {clock(one.b)}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {cut.loose.length > 0 && (
            <div data-slot="loose">
              <div className="text-xs font-medium text-muted-foreground">Notes on this cut that fit no piece of it now</div>
              <NotesList notes={cut.loose} scopes={SCOPES} onTakeBack={takeBack} />
            </div>
          )}
          <p className="text-xs text-muted-foreground">
            The page plays the recordings as they are: what is said, when, and where the short’s window sits. Captions, grades, dissolves and framing that follows a face are the render’s;{' '}
            <em>Render preview</em> shows them.
          </p>
        </PopoverContent>
      </Popover>
      {making.state === 'done' && (
        <Tip text={making.rev !== cut.rev ? 'Watch the preview. It was made before the script’s last change' : 'Watch the preview that was made'} side="bottom">
          <Button variant="outline" size="icon-sm" aria-label="Watch the preview" onClick={() => setWatching(true)} data-slot="watch">
            <MonitorPlay />
          </Button>
        </Tip>
      )}
      <Tip text="Make a small copy as the render makes it: captions, grades, dissolves and framing that follows a face" side="bottom">
        <Button size="sm" disabled={making.state === 'running'} onClick={render} data-slot="render">
          {making.state === 'running' ? <Spinner decorative /> : <Clapperboard />}
          <span className="max-sm:hidden">{making.state === 'running' ? 'Rendering' : 'Render preview'}</span>
        </Button>
      </Tip>
    </>
  );

  return (
    <Frame
      title={cut.script}
      hint={`${cut.script}\nNotes are written as ${cut.by.replace(/^person:/, '')}`}
      progress={
        <span className="tabular min-w-0 truncate text-sm text-muted-foreground" data-slot="summary">
          {summary}
        </span>
      }
      actions={actions}
      onKeys={() => setKeys(true)}
    >
      {cut.problems.length > 0 && (
        <Alert variant="warning" className="shrink-0" data-slot="problems">
          <TriangleAlert />
          <AlertDescription>
            {cut.problems.map((one) => (
              <div key={one}>{one}</div>
            ))}
          </AlertDescription>
        </Alert>
      )}
      <div className="flex min-h-0 flex-1 gap-3 max-lg:flex-col max-lg:overflow-y-auto" data-slot="work">
        <section className="flex min-w-0 flex-1 flex-col gap-2 lg:min-h-0">
          <Stage player={player} picture={shown?.frame?.picture ?? null} className="max-lg:h-[46vh] max-lg:min-h-56 max-lg:shrink-0 lg:min-h-0 lg:flex-1">
            {(rect) =>
              shown?.frame?.picture ? (
                <FrameBox
                  ref={box}
                  key={shown.line}
                  rect={rect}
                  piece={shown}
                  frame={shown.frame}
                  cast={cut.cast}
                  follows={cut.follows}
                  zooms={cut.zooms}
                  editing={shown.line === selected && !player.playing}
                  end={end}
                  onEnd={(next) => {
                    setEnd(next);
                    player.stand(shown.line, next ? Math.max(length(shown) - 0.05, 0) : 0);
                  }}
                  working={cut.working}
                  onWorkOut={workOut}
                  onGrab={() => {
                    const at = player.now();
                    if (!end && at && at.into > 0.05) player.stand(shown.line, 0);
                  }}
                  onFrame={frame}
                />
              ) : null
            }
          </Stage>
          <div className="flex min-h-8 shrink-0 items-center gap-3" data-slot="transport">
            <Tip text={player.playing ? 'Pause' : 'Play'} keys="Space">
              <Button variant="outline" size="icon-sm" aria-label={player.playing ? 'Pause' : 'Play'} onClick={toggle} disabled={!live.length} data-slot="play">
                {player.playing ? <Pause /> : <Play />}
              </Button>
            </Tip>
            <span ref={time} className="tabular shrink-0 text-xs text-muted-foreground" data-slot="time">
              0:00.0 / {short(cut.seconds)}
            </span>
            {cut.working.state === 'running' ? (
              <span className="flex min-w-0 items-center gap-2 text-xs text-muted-foreground" data-slot="working">
                <Spinner decorative /> <span className="truncate">Working out the framing: {cut.working.said}</span>
              </span>
            ) : making.state === 'running' ? (
              <span className="flex min-w-0 items-center gap-2 text-xs text-muted-foreground" data-slot="making">
                <Spinner decorative /> <span className="truncate">Making the preview: {making.said}</span>
              </span>
            ) : !piece ? (
              <span className="min-w-0 truncate text-xs text-muted-foreground max-sm:hidden" data-slot="nothing-chosen">
                Click a piece to trim it, set its window, or say what is right or wrong with it. Drag an edge to trim, drag a piece to move it.
              </span>
            ) : null}
            <span className="grow" />
            {dropped.length > 0 && (
              <div className="flex min-w-0 items-center gap-1.5 overflow-x-auto text-xs text-muted-foreground" data-slot="dropped">
                <span className="shrink-0">Dropped</span>
                {dropped.map((one) => (
                  <Tip key={one.line} text="Bring it back">
                    <Button variant="outline" size="xs" onClick={() => void act('/api/restore', { line: one.line }, { line: () => one.line })} className="max-w-48 shrink-0">
                      <Undo2 />
                      <span className="truncate">
                        {one.who}: {one.words}
                      </span>
                    </Button>
                  </Tip>
                ))}
              </div>
            )}
          </div>
        </section>
        {piece && (
          <Selected
            key={piece.line}
            cut={cut}
            piece={piece}
            place={[live.indexOf(piece), live.length]}
            end={end}
            about={last?.line === piece.line ? last.about : 'span'}
            stretch={stretch}
            scopes={SCOPES}
            onPlay={(tail) =>
              player.play({
                id: piece.line,
                into: tail ? Math.max(0, length(piece) - 2) : 0,
                once: true,
              })
            }
            onTrim={(change) => act('/api/trim', { line: piece.line, ...change }, { about: 'span' })}
            onHere={() => {
              const at = player.now();
              return at && at.clip.id === piece.line ? piece.a + at.into : null;
            }}
            onMove={(by) => move(piece.line, live.indexOf(piece) + by)}
            onDrop={() => drop(piece.line)}
            onFrame={frame}
            onMark={setMarkAt}
            onKeep={keep}
            onTakeBack={takeBack}
            onClose={() => choose(null)}
          />
        )}
      </div>
      <div className="shrink-0 border-t pt-2.5 pb-1.5" data-slot="strip-row">
        {live.length ? (
          <Strip
            ref={strip}
            pieces={live.map((one, n) => ({
              id: one.line,
              length: length(one),
              title: one.who,
              text: one.words,
              missing: one.file == null || !!player.bad[one.file],
              join: n > 0 && one.join ? (one.join.kind === 'cut' ? 'cut' : 'soft') : null,
              flag: saved === one.line ? 'saved' : null,
              marks: one.notes.length ? <span className="size-1.5 rounded-full bg-primary" title={count(one.notes.length, 'note')} /> : null,
            }))}
            selected={selected}
            onSelect={select}
            onTrim={trim}
            onMove={move}
            onRemove={drop}
          />
        ) : (
          <p className="flex h-[52px] items-center justify-center rounded-md border border-dashed text-sm text-muted-foreground" data-slot="no-pieces">
            {dropped.length ? 'Every piece is dropped. Bring one back, above.' : 'The script has no lines that play.'}
          </p>
        )}
      </div>

      <Keys open={keys} onOpenChange={setKeys} groups={KEYS} />
      <Dialog open={watching && making.state === 'done'} onOpenChange={setWatching}>
        <DialogPopup className="sm:max-w-3xl" data-slot="made">
          <DialogHeader>
            <DialogTitle>The preview</DialogTitle>
            <DialogDescription>
              {making.rev !== cut.rev ? 'Made before the script’s last change: render it again to see the script as it is now.' : 'A small copy, made as the render makes it.'}
            </DialogDescription>
          </DialogHeader>
          <DialogPanel className="flex flex-col gap-3">
            <video controls playsInline className="max-h-[60vh] w-full rounded-lg bg-black" src={`/rendered?r=${encodeURIComponent(`${making.rev}-${making.said}`)}`} />
            {(making.notes ?? []).map((note) => (
              <div key={note} className="text-xs text-muted-foreground">
                {note}
              </div>
            ))}
            <div className="flex items-center gap-2 text-xs text-muted-foreground">
              <span className="shrink-0">The short itself:</span>
              <code className="min-w-0 flex-1 truncate rounded bg-muted px-1.5 py-1" title={command}>
                {command}
              </code>
              <Button variant="ghost" size="xs" onClick={() => void copy(command, 'The command that makes the short')} data-slot="copy-command">
                <ClipboardCopy />
                Copy
              </Button>
            </div>
          </DialogPanel>
          <DialogFooter>
            <Button variant="outline" onClick={() => setWatching(false)}>
              Close
            </Button>
            <Button disabled={making.rev === cut.rev} onClick={render}>
              <Clapperboard />
              Render again
            </Button>
          </DialogFooter>
        </DialogPopup>
      </Dialog>
    </Frame>
  );
}
