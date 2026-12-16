import { Alert, AlertDescription, AlertTitle } from '@constructive-io/ui/alert';
import { Button } from '@constructive-io/ui/button';
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogPanel, DialogPopup, DialogTitle } from '@constructive-io/ui/dialog';
import { Input } from '@constructive-io/ui/input';
import { Spinner } from '@constructive-io/ui/spinner';
import { Ban, GripVertical, Plus, RotateCcw, TriangleAlert, Undo2, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';

import { Tip } from '../shared/Tip';
import { post, said } from '../shared/api';
import { cn } from '../shared/cn';
import { count } from '../shared/words';

type Told = { chips: string[]; chips_own: boolean };
const MOST = 60;
const LETTERS = 80;

/**
 * The reasons the run offers, changed here: one added, one renamed where it stands, one dragged to another
 * place, one taken off. Kept as `chips.txt` in the run's folder, which is what the engine reads.
 */
export function Reasons({
  open,
  onOpenChange,
  chips,
  own,
  usual,
  onSaved,
}: {
  open: boolean;
  onOpenChange(open: boolean): void;
  chips: string[];
  /** The run has a list of its own now. */
  own: boolean;
  usual: string[];
  onSaved(told: Told, what: string): void;
}) {
  const [list, setList] = useState(chips);
  const [adding, setAdding] = useState('');
  const [renaming, setRenaming] = useState<number | null>(null);
  const [drag, setDrag] = useState<{ from: number; to: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [resetting, setResetting] = useState(false);
  const add = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (!open) return;
    setList(chips);
    setAdding('');
    setRenaming(null);
    setProblem(null);
    setResetting(false);
  }, [open, chips]);

  const changed = JSON.stringify(list) !== JSON.stringify(chips);
  const fresh = adding.trim().replace(/\s+/g, ' ');
  const refused = !fresh ? null : fresh.startsWith('#') ? 'A reason cannot start with #' : list.includes(fresh) ? 'That one is on the list already' : list.length >= MOST ? `${MOST} reasons at most` : null;
  const put = () => {
    if (!fresh || refused) return;
    setList([...list, fresh]);
    setAdding('');
    add.current?.focus();
  };
  const rename = (n: number, to: string) => {
    const next = to.trim().replace(/\s+/g, ' ');
    setRenaming(null);
    if (!next) return setList(list.filter((_, at) => at !== n));
    if (next === list[n] || next.startsWith('#') || list.includes(next)) return;
    setList(list.map((one, at) => (at === n ? next : one)));
  };
  const save = async (body: { chips: string[] } | { usual: true }, what: string) => {
    setBusy(true);
    setProblem(null);
    try {
      onSaved(await post<Told>('/api/chips', body), what);
      onOpenChange(false);
    } catch (error) {
      setProblem(said(error));
    } finally {
      setBusy(false);
    }
  };

  if (resetting)
    return (
      <Dialog open={open} onOpenChange={(next) => !busy && (next ? null : setResetting(false))}>
        <DialogPopup className="sm:max-w-lg" data-slot="usual-card">
          <DialogHeader>
            <DialogTitle>Go back to the usual reasons?</DialogTitle>
            <DialogDescription data-slot="sentence">
              This run’s own list of {count(chips.length, 'reason')} is taken away, and the {usual.length} the engine comes with are offered again.
            </DialogDescription>
          </DialogHeader>
          <DialogPanel className="flex flex-col gap-4">
            <div className="flex flex-col gap-1.5">
              <div className="text-xs font-medium text-muted-foreground">The run’s list now. What is struck through is no longer offered.</div>
              <div className="flex max-h-28 flex-wrap gap-1.5 overflow-y-auto rounded-md border bg-muted/30 p-2" data-slot="going">
                {chips.map((chip) => (
                  <span key={chip} className={cn('rounded-full border bg-background px-2 py-0.5 text-xs', usual.includes(chip) ? 'text-muted-foreground' : 'line-through')} title={usual.includes(chip) ? 'One of the usual ones: it stays' : undefined}>
                    {chip}
                  </span>
                ))}
              </div>
            </div>
            <div className="flex flex-col gap-1.5 text-sm">
              <div className="flex items-start gap-2">
                <Ban className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" />
                <span>No answer is changed: each one already given keeps the reason it was given.</span>
              </div>
              <div className="flex items-start gap-2">
                <Undo2 className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" />
                <span>
                  The run’s <code className="rounded bg-muted px-1 py-0.5 text-xs">chips.txt</code> is deleted. The list can be written again here, but it is not kept anywhere to bring back.
                </span>
              </div>
            </div>
            {problem && (
              <Alert variant="destructive" data-slot="refused">
                <TriangleAlert />
                <AlertTitle>That was not done</AlertTitle>
                <AlertDescription>{problem}</AlertDescription>
              </Alert>
            )}
          </DialogPanel>
          <DialogFooter>
            <Button variant="outline" onClick={() => setResetting(false)} disabled={busy}>
              Cancel
            </Button>
            <Button variant="destructive" onClick={() => void save({ usual: true }, 'The usual reasons are offered again')} disabled={busy} data-slot="confirm">
              {busy && <Spinner decorative />}
              Take the run’s list away
            </Button>
          </DialogFooter>
        </DialogPopup>
      </Dialog>
    );

  return (
    <Dialog open={open} onOpenChange={(next) => !busy && onOpenChange(next)}>
      <DialogPopup className="sm:max-w-xl" data-slot="reasons-card">
        <DialogHeader>
          <DialogTitle>The reasons offered</DialogTitle>
          <DialogDescription>
            {own ? 'This run has a list of its own.' : 'These are the usual ones. Change them, and this run has a list of its own.'} Click one to rename it, drag it to move it.
          </DialogDescription>
        </DialogHeader>
        <DialogPanel className="flex flex-col gap-4">
          <ul className="flex flex-wrap gap-1.5" data-slot="reason-list">
            {list.map((chip, n) =>
              renaming === n ? (
                <li key={`${chip}:edit`}>
                  <Input
                    size="sm"
                    autoFocus
                    defaultValue={chip}
                    maxLength={LETTERS}
                    aria-label={`Rename ${chip}`}
                    className="h-8 w-48"
                    onFocus={(event) => event.target.select()}
                    onBlur={(event) => rename(n, event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === 'Enter') {
                        event.preventDefault();
                        rename(n, event.currentTarget.value);
                      } else if (event.key === 'Escape') {
                        event.stopPropagation();
                        setRenaming(null);
                      }
                    }}
                  />
                </li>
              ) : (
                <li
                  key={chip}
                  draggable
                  data-reason={chip}
                  onDragStart={(event) => {
                    event.dataTransfer.effectAllowed = 'move';
                    event.dataTransfer.setData('text/plain', chip);
                    setDrag({ from: n, to: n });
                  }}
                  onDragOver={(event) => {
                    if (!drag) return;
                    event.preventDefault();
                    if (drag.to !== n) setDrag({ ...drag, to: n });
                  }}
                  onDragEnd={() => setDrag(null)}
                  onDrop={(event) => {
                    event.preventDefault();
                    if (drag && drag.from !== n) {
                      const next = [...list];
                      const [moved] = next.splice(drag.from, 1);
                      next.splice(n, 0, moved);
                      setList(next);
                    }
                    setDrag(null);
                  }}
                  className={cn(
                    'group flex h-8 items-center rounded-full border bg-muted/40 text-sm transition-colors',
                    drag?.from === n && 'opacity-40',
                    drag && drag.to === n && drag.from !== n && 'border-primary bg-primary/10',
                  )}
                >
                  <GripVertical className="ms-1 size-3.5 shrink-0 cursor-grab text-muted-foreground/60" aria-hidden />
                  <Tip text="Rename">
                    <button type="button" data-slot="reason-rename" className="max-w-56 truncate rounded px-1 outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring" onClick={() => setRenaming(n)}>
                      {chip}
                    </button>
                  </Tip>
                  <Tip text="Take it off the list">
                    <button
                      type="button"
                      aria-label={`Take ${chip} off the list`}

                      onClick={() => setList(list.filter((_, at) => at !== n))}
                      className="me-1 flex size-5 items-center justify-center rounded-full text-muted-foreground outline-none hover:bg-destructive/15 hover:text-destructive focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      <X className="size-3" />
                    </button>
                  </Tip>
                </li>
              ),
            )}
            {!list.length && <li className="w-full rounded-md border border-dashed px-3 py-4 text-center text-sm text-muted-foreground">No reasons. Add one below, or go back to the usual ones.</li>}
          </ul>
          <div className="flex flex-col gap-1">
            <div className="flex items-center gap-2">
              <Input
                ref={add}
                size="sm"
                placeholder="Another reason, then Enter"
                aria-label="Another reason"
                maxLength={LETTERS}
                value={adding}
                onChange={(event) => setAdding(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter') {
                    event.preventDefault();
                    put();
                  }
                }}
                data-slot="reason-add"
              />
              <Button variant="outline" size="sm" onClick={put} disabled={!fresh || !!refused}>
                <Plus />
                Add
              </Button>
            </div>
            <p className={cn('min-h-4 text-xs', refused ? 'text-destructive' : 'text-muted-foreground')}>
              {refused ?? `${count(list.length, 'reason')}. Answers already given keep the reason they were given.`}
            </p>
          </div>
          {problem && (
            <Alert variant="destructive" data-slot="refused">
              <TriangleAlert />
              <AlertTitle>That was not done</AlertTitle>
              <AlertDescription>{problem}</AlertDescription>
            </Alert>
          )}
        </DialogPanel>
        <DialogFooter className="sm:justify-between">
          <Button variant="ghost" onClick={() => setResetting(true)} disabled={busy || !own} title={own ? 'Take this run’s list away' : 'These are the usual ones already'} data-slot="usual">
            <RotateCcw />
            The usual ones…
          </Button>
          <div className="flex flex-col-reverse gap-2 sm:flex-row">
            <Button variant="outline" onClick={() => onOpenChange(false)} disabled={busy}>
              Cancel
            </Button>
            <Button onClick={() => void save({ chips: list }, `${count(list.length, 'reason')} kept for this run`)} disabled={busy || !changed || !list.length} data-slot="confirm">
              {busy && <Spinner decorative />}
              Keep these reasons
            </Button>
          </div>
        </DialogFooter>
      </DialogPopup>
    </Dialog>
  );
}
