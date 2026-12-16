import { Button } from '@constructive-io/ui/button';
import { toast as shown } from '@constructive-io/ui/toast';
import { CircleCheck, FolderOpen, Undo2, X } from 'lucide-react';
import { toast } from 'sonner';

import { Refused, said } from './api';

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
  toast.custom(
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
}

/** Every message that is up is taken down. */
export const dismissToasts = (): void => void toast.dismiss();

/** A small word that something was saved, or not. */
export const say = shown;

/** What the engine refused, or that it did not answer, said in the one manner. */
export const refused = (error: unknown, message = 'That was not done'): void =>
  void shown.error({
    message: error instanceof Refused ? message : 'The engine did not answer',
    description: said(error),
  });
