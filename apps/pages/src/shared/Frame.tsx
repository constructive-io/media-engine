import { Button } from '@constructive-io/ui/button';
import { Toaster } from '@constructive-io/ui/sonner';
import { Spinner } from '@constructive-io/ui/spinner';
import { TooltipProvider } from '@constructive-io/ui/tooltip';
import { CircleHelp, TriangleAlert } from 'lucide-react';
import { type ReactNode, useEffect } from 'react';

import { Tip } from './Tip';
import { cn } from './cn';
import { letGo } from './pressed';
import { useTheme } from './theme';

/**
 * The frame every page of the engine sits in. It fills the window and never scrolls as a whole: a header one
 * row high, and under it the page, which scrolls inside itself where it needs to.
 *
 * The header reads the same on every page, left to right: what is open, how far through it the page is, the
 * parts of the page when it has parts, then what can be done to all of it, and last the keys. Where the window
 * is narrow the parts take a row of their own under the rest, and nothing is squeezed or cut off.
 *
 * Light or dark as the machine is. What the engine says is said at the top, in the middle, under the header: clear of the controls at either side.
 */
export function Frame({
  title,
  hint,
  progress,
  tabs,
  actions,
  onKeys,
  flush = false,
  children,
}: {
  /** What is open: a file, a folder, a run. Cut short when it is long; `hint` says it whole. */
  title: string;
  hint?: string;
  progress?: ReactNode;
  /** The parts of a page that has parts. */
  tabs?: ReactNode;
  actions?: ReactNode;
  /** Opens the list of keys: the last button of the header, on every page. */
  onKeys?(): void;
  /** The page goes edge to edge, with no space around it. */
  flush?: boolean;
  children: ReactNode;
}) {
  const theme = useTheme();
  useEffect(() => {
    window.addEventListener('click', letGo);
    return () => window.removeEventListener('click', letGo);
  }, []);
  return (
    <TooltipProvider>
      <div className="flex h-dvh min-h-80 flex-col overflow-hidden bg-background text-foreground">
        <header className="flex min-h-12 shrink-0 flex-wrap items-center gap-x-4 gap-y-1.5 border-b px-3 py-1.5 sm:px-4" data-slot="header">
          <div className={cn('flex min-w-[7ch] items-center gap-x-4', tabs ? 'shrink' : 'flex-1')}>
            <h1 className="max-w-[28ch] min-w-[7ch] shrink truncate text-base font-semibold max-sm:max-w-[14ch]" title={hint ?? title} data-slot="title">
              {title}
            </h1>
            {progress}
          </div>
          {tabs && <div className="max-w-full min-w-0 flex-1 overflow-x-auto max-xl:order-last max-xl:basis-full">{tabs}</div>}
          {(actions || onKeys) && (
            <div className="ms-auto flex shrink-0 items-center gap-1.5" data-slot="actions">
              {actions}
              {onKeys && (
                <Tip text="Keys" keys="?" side="bottom">
                  <Button variant="ghost" size="icon-sm" aria-label="Keys" data-slot="keys-button" onClick={onKeys}>
                    <CircleHelp />
                  </Button>
                </Tip>
              )}
            </div>
          )}
        </header>
        <main className={cn('flex min-h-0 flex-1 flex-col', !flush && 'gap-2 px-3 pt-2 pb-[max(0.5rem,env(safe-area-inset-bottom))] sm:px-4')}>{children}</main>
      </div>
      <Toaster position="top-center" offset={{ top: 60 }} mobileOffset={{ top: 60 }} theme={theme} />
    </TooltipProvider>
  );
}

/** A page that has not heard from the engine yet: one line in the middle of it, and nothing that jumps when it has. */
export function Loading({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-0 flex-1 items-center justify-center gap-2 text-sm text-muted-foreground" role="status" data-slot="loading">
      <Spinner decorative /> {children}
    </div>
  );
}

/** A page the engine could not fill: what it said, in the middle of the page. */
export function Failed({ title = 'The engine did not answer', children }: { title?: string; children: ReactNode }) {
  return (
    <div className="flex min-h-0 flex-1 items-center justify-center p-4" role="alert" data-slot="failed">
      <div className="flex max-w-lg flex-col items-center gap-2 text-center">
        <span className="flex size-9 items-center justify-center rounded-lg bg-destructive/10 text-destructive">
          <TriangleAlert className="size-4.5" />
        </span>
        <p className="text-sm font-medium">{title}</p>
        <p className="text-sm break-words text-muted-foreground">{children}</p>
      </div>
    </div>
  );
}
