import { Button } from '@constructive-io/ui/button';
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogPanel, DialogPopup, DialogTitle } from '@constructive-io/ui/dialog';
import { Input } from '@constructive-io/ui/input';
import { Kbd } from '@constructive-io/ui/kbd';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@constructive-io/ui/select';
import { Slider } from '@constructive-io/ui/slider';
import { Play, Plus } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';

import { get } from '../shared/api';
import { clock } from '../shared/time';
import type { Cut, Piece } from './types';

export type PieceAsked = { after: number | null; file: number; a: number; b: number; who: string; words?: string };

/**
 * A new piece, cut from one of the script's recordings: the recording played here, the stretch marked on it by
 * dragging its two ends (or with I and O where the player is), who says it, and its words: those kept beside the
 * recording, when they are, else typed.
 */
export function AddPiece({ cut, after, open, onOpenChange, onAdd }: { cut: Cut; after: Piece | null; open: boolean; onOpenChange(open: boolean): void; onAdd(asked: PieceAsked): Promise<unknown> }) {
  const video = useRef<HTMLVideoElement>(null);
  const [file, setFile] = useState(cut.sources[0]?.file ?? 0);
  const [length, setLength] = useState(0);
  const [range, setRange] = useState<[number, number]>([0, 0]);
  const last = [...cut.pieces].reverse().find((one) => !one.dropped);
  const [who, setWho] = useState(after?.who ?? last?.who ?? cut.speakers[0] ?? '');
  const [heard, setHeard] = useState<{ known: boolean; words: string } | null>(null);
  const [typed, setTyped] = useState('');
  const [busy, setBusy] = useState(false);
  const stop = useRef<number | null>(null);

  useEffect(() => {
    if (!open) return;
    setWho(after?.who ?? last?.who ?? cut.speakers[0] ?? '');
    setTyped('');
    // Where it is likely wanted: on from the end of the piece it goes after, when that is this recording's.
    setFile(after?.file != null && cut.sources.some((one) => one.file === after.file) ? after.file : (cut.sources[0]?.file ?? 0));
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    setLength(0);
    setHeard(null);
  }, [file]);
  // The words kept beside the recording for the stretch marked, asked for once the ends stop moving.
  useEffect(() => {
    if (!open || !length || range[1] <= range[0]) return;
    const timer = window.setTimeout(() => {
      get<{ known: boolean; words: string }>('/api/heard', { i: file, a: range[0].toFixed(3), b: range[1].toFixed(3) })
        .then(setHeard)
        .catch(() => setHeard({ known: false, words: '' }));
    }, 250);
    return () => window.clearTimeout(timer);
  }, [open, file, range, length]);

  const loaded = () => {
    const total = video.current!.duration;
    if (!Number.isFinite(total)) return;
    setLength(total);
    const from = after?.file === file ? Math.min(after.b - after.offset, Math.max(total - 0.5, 0)) : 0;
    setRange([Math.round(from * 100) / 100, Math.round(Math.min(from + 3, total) * 100) / 100]);
    video.current!.currentTime = from;
  };
  const mark = (end: 0 | 1) => {
    const at = Math.round((video.current?.currentTime ?? 0) * 100) / 100;
    // An end marked past the other takes the stretch with it, at the length it had.
    setRange(([a, b]) => (end === 0 ? [at, at < b - 0.05 ? b : Math.min(at + (b - a), length)] : [at > a + 0.05 ? a : Math.max(at - (b - a), 0), at]));
  };
  const play = () => {
    const element = video.current;
    if (!element) return;
    element.currentTime = range[0];
    stop.current = range[1];
    void element.play();
  };
  const words = heard?.known ? heard.words : typed.trim();
  const add = async () => {
    setBusy(true);
    try {
      await onAdd({ after: after?.line ?? null, file, a: range[0], b: range[1], who, ...(heard?.known ? {} : typed.trim() ? { words: typed.trim() } : {}) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogPopup
        className="sm:max-w-3xl"
        data-slot="add-piece"
        onKeyDown={(event) => {
          if ((event.target as HTMLElement).tagName === 'INPUT') return;
          if (event.key === 'i' || event.key === 'I') mark(0);
          else if (event.key === 'o' || event.key === 'O') mark(1);
        }}
      >
        <DialogHeader>
          <DialogTitle>Add a piece</DialogTitle>
          <DialogDescription>{after ? `Mark the stretch of the recording it is cut from. It goes after ${after.who}: “${after.words.length > 60 ? `${after.words.slice(0, 60)}…` : after.words}”.` : 'Mark the stretch of the recording it is cut from. It goes at the end.'}</DialogDescription>
        </DialogHeader>
        <DialogPanel className="flex flex-col gap-3">
          {cut.sources.length > 1 && (
            <Select value={String(file)} onValueChange={(value) => setFile(Number(value))}>
              <SelectTrigger size="sm" aria-label="The recording" data-slot="add-source">
                <SelectValue>{(value: string) => cut.sources.find((one) => String(one.file) === value)?.name}</SelectValue>
              </SelectTrigger>
              <SelectContent>
                {cut.sources.map((one) => (
                  <SelectItem key={one.file} value={String(one.file)}>
                    {one.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          )}
          <video
            ref={video}
            key={file}
            src={`/media?i=${file}`}
            controls
            playsInline
            preload="metadata"
            className="max-h-[42vh] w-full rounded-lg bg-black"
            onLoadedMetadata={loaded}
            onTimeUpdate={(event) => {
              if (stop.current != null && event.currentTarget.currentTime >= stop.current) {
                event.currentTarget.pause();
                stop.current = null;
              }
            }}
          />
          <div className="flex items-center gap-3" data-slot="add-range">
            <Slider
              min={0}
              max={Math.max(length, 0.1)}
              step={0.01}
              value={range}
              disabled={!length}
              aria-label="The stretch: where it starts and where it ends"
              onValueChange={(value, details) => {
                const next = value as number[];
                const [a, b] = [Math.min(next[0], next[1] - 0.05), Math.max(next[1], next[0] + 0.05)];
                // The picture follows the end that is being dragged.
                const moved = (details as { activeThumbIndex?: number } | undefined)?.activeThumbIndex === 1 || (a === range[0] && b !== range[1]) ? b : a;
                if (video.current && Number.isFinite(moved)) {
                  video.current.pause();
                  video.current.currentTime = moved;
                }
                setRange([Math.max(a, 0), b]);
              }}
            />
          </div>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="tabular" data-slot="add-said">
              {clock(range[0])} – {clock(range[1])} · {(range[1] - range[0]).toFixed(2)} s
            </span>
            <span className="grow" />
            <Button variant="outline" size="xs" onClick={() => mark(0)} data-slot="add-in">
              Start here <Kbd>I</Kbd>
            </Button>
            <Button variant="outline" size="xs" onClick={() => mark(1)} data-slot="add-out">
              End here <Kbd>O</Kbd>
            </Button>
            <Button variant="outline" size="xs" onClick={play} disabled={!length} data-slot="add-play">
              <Play />
              Play the stretch
            </Button>
          </div>
          <div className="flex flex-wrap items-center gap-3 border-t pt-3">
            <label className="flex items-center gap-2 text-sm">
              <span className="shrink-0 text-muted-foreground">Said by</span>
              <Select value={who} onValueChange={(value) => setWho(value as string)}>
                <SelectTrigger size="sm" className="w-36" aria-label="Who says it" data-slot="add-who">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {cut.speakers.map((one) => (
                    <SelectItem key={one} value={one}>
                      {one}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </label>
            {heard?.known ? (
              <p className="min-w-0 flex-1 text-sm" data-slot="add-heard">
                <span className="text-muted-foreground">Its words, from the recording’s: </span>
                {heard.words ? `“${heard.words}”` : 'none are said in this stretch, so it gets no caption.'}
              </p>
            ) : (
              <Input size="sm" className="min-w-0 flex-1" aria-label="What is said in it, for the captions" placeholder="What is said in it, for the captions (left empty: no caption)" value={typed} onChange={(event) => setTyped(event.target.value)} data-slot="add-words" />
            )}
          </div>
        </DialogPanel>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button disabled={!length || busy || range[1] - range[0] < 0.05} onClick={() => void add()} data-slot="add-confirm">
            <Plus />
            Add {(range[1] - range[0]).toFixed(1)} s{words ? '' : ', no caption'}
          </Button>
        </DialogFooter>
      </DialogPopup>
    </Dialog>
  );
}
