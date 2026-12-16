import { Button } from '@constructive-io/ui/button';
import { toast as shown } from '@constructive-io/ui/toast';
import { CircleCheck, FolderOpen, Undo2, X } from 'lucide-react';
import { useEffect } from 'react';
import { toast } from 'sonner';

import { Refused, Unreached, said } from './api';
import { keyName, overlaid, typing } from './pressed';

// What was done that can be undone, the latest last: Undo in its message takes one back, and so does ⌘Z.
const undoable: { id: string | number; undo: () => void }[] = [];

// What a page says of what it did, in one place and one manner on every page: a small word (`say`), the engine's
// refusal (`refused`), and what was done to files or to the work, with a way to undo it (`resultToast`).

/**
 * What was just done to files on disk, said where the page's other messages are: what happened, where the
 * files are now, a way to see them in the file manager, and a way to undo it when it can be undone.
 */
export function resultToast({
  message,
  description,
  reveal,
  manager,
  undo,
  problems,
}: {
  message: string;
  description?: string;
  /** Show where the files went in the file manager. */
  reveal?: () => void;
  /** What the machine calls its file manager; needed with `reveal`. */
  manager?: string;
  undo?: () => void;
  problems?: string[];
}): void {
  const shownAs = toast.custom(
    (id) => (
      <div data-slot="result" role="status" className="w-full rounded-md border bg-background px-4 py-3 text-foreground shadow-lg sm:w-[var(--width)]">
        <div className="flex gap-3">
          <CircleCheck className="mt-0.5 size-4 shrink-0 text-success" aria-hidden />
          <div className="flex min-w-0 grow flex-col gap-1">
            <p className="text-sm font-medium">{message}</p>
            {description && <p className="text-sm break-words text-muted-foreground">{description}</p>}
            {problems && problems.length > 0 && <p className="text-sm break-words text-warning">{problems.length === 1 ? problems[0] : `${problems[0]} (and ${problems.length - 1} more)`}</p>}
            {(reveal || undo) && (
              <div className="mt-1.5 flex flex-wrap gap-2">
                {undo && (
                  <Button
                    size="xs"
                    variant="outline"
                    data-slot="result-undo"
                    onClick={() => {
                      toast.dismiss(id);
                      const at = undoable.findIndex((one) => one.id === id);
                      if (at >= 0) undoable.splice(at, 1);
                      undo();
                    }}
                  >
                    <Undo2 />
                    Undo
                  </Button>
                )}
                {reveal && (
                  <Button size="xs" variant="ghost" data-slot="result-reveal" onClick={reveal}>
                    <FolderOpen />
                    Show in {manager ?? 'the file manager'}
                  </Button>
                )}
              </div>
            )}
          </div>
          <Button variant="ghost" size="icon-xs" className="-me-1.5 -mt-1 shrink-0" aria-label="Close this message" onClick={() => toast.dismiss(id)}>
            <X />
          </Button>
        </div>
      </div>
    ),
    { duration: undo ? 20000 : 10000 },
  );
  if (undo) undoable.push({ id: shownAs, undo });
}

/** Undo the last thing done that can be undone, whether its message is still up or not. False when there is none. */
export function undoLast(): boolean {
  const last = undoable.pop();
  if (!last) return false;
  toast.dismiss(last.id);
  last.undo();
  return true;
}

/**
 * ⌘Z (Ctrl-Z) anywhere on the page undoes the last thing done that can be undone, and again for the one before
 * it. In a field it is the field's own undo; while a card or a menu is open it does nothing.
 */
export function useUndoKey(): void {
  useEffect(() => {
    const pressed = (event: KeyboardEvent) => {
      if (!(event.metaKey || event.ctrlKey) || event.shiftKey || event.altKey || keyName(event) !== 'z') return;
      if (typing(event.target) || overlaid()) return;
      event.preventDefault();
      if (!undoLast()) shown.info({ message: 'Nothing to undo', description: 'Nothing done on this page since it was opened is waiting to be undone.' });
    };
    window.addEventListener('keydown', pressed);
    return () => window.removeEventListener('keydown', pressed);
  }, []);
}

/** Every message that is up is taken down. */
export const dismissToasts = (): void => void toast.dismiss();

/** A small word that something was saved, or not. */
export const say = shown;

/**
 * What the engine refused, or that it did not answer, said in the one manner. An engine that is not there at all
 * is not said here: the frame says it once, over the page, and tries again by itself.
 */
export const refused = (error: unknown, message = 'That was not done'): void => {
  if (error instanceof Unreached) return;
  shown.error({
    message: error instanceof Refused ? message : 'The engine did not answer',
    description: said(error),
  });
};
