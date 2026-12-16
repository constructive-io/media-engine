import { Button } from '@constructive-io/ui/button';
import { type ReactNode, useCallback, useState } from 'react';

import { cn } from './cn';

const name = (id: string): string => `media-coach:${id}`;

/** Whether a first-use hint was put away in this browser, and the way to put it away for good. */
export function useCoach(id: string): [boolean, () => void] {
  const [seen, setSeen] = useState<boolean>(() => {
    try {
      return localStorage.getItem(name(id)) != null;
    } catch {
      return false;
    }
  });
  const dismiss = useCallback(() => {
    setSeen(true);
    try {
      localStorage.setItem(name(id), '1');
    } catch {
      /* nowhere to keep it: it is shown again next time */
    }
  }, [id]);
  return [!seen, dismiss];
}

/**
 * A first-use hint, tied to the control it explains: a few words in a small bubble that points at it, shown
 * once and put away with its button (remembered in this browser). It lies over the page and moves nothing; it is
 * not a card, so the page's keys go on working under it.
 *
 * Wrap the control: `<Coach show={…} onDismiss={…} title="…">…the control…</Coach>`.
 */
export function Coach({
  show,
  onDismiss,
  title,
  children,
  text,
  side = 'top',
  align = 'start',
}: {
  show: boolean;
  onDismiss(): void;
  title: ReactNode;
  /** The sentence under the title. */ text?: ReactNode;
  side?: 'top' | 'bottom';
  align?: 'start' | 'end';
  children: ReactNode;
}) {
  return (
    <span className="relative inline-flex">
      {children}
      {show && (
        <span
          role="note"
          data-slot="coach"
          className={cn(
            'pop-in absolute z-30 flex w-72 max-w-[80vw] flex-col gap-1.5 rounded-lg border bg-popover p-3 text-start text-sm text-popover-foreground shadow-lg',
            side === 'top' ? 'bottom-[calc(100%+10px)]' : 'top-[calc(100%+10px)]',
            align === 'start' ? 'left-0' : 'right-0',
          )}
        >
          <span className="font-medium text-pretty">{title}</span>
          {text && <span className="text-pretty text-muted-foreground">{text}</span>}
          <span className="mt-0.5 flex justify-end">
            <Button size="xs" variant="outline" onClick={onDismiss} data-slot="coach-dismiss">
              Got it
            </Button>
          </span>
          <span
            aria-hidden
            className={cn('absolute size-2.5 rotate-45 border bg-popover', side === 'top' ? '-bottom-[6px] border-t-0 border-l-0' : '-top-[6px] border-r-0 border-b-0', align === 'start' ? 'left-5' : 'right-5')}
          />
        </span>
      )}
    </span>
  );
}
