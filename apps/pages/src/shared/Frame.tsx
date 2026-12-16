import { Button } from '@constructive-io/ui/button';
import { Skeleton } from '@constructive-io/ui/skeleton';
import { Toaster } from '@constructive-io/ui/sonner';
import { Spinner } from '@constructive-io/ui/spinner';
import { TooltipProvider } from '@constructive-io/ui/tooltip';
import { CircleHelp, Search, TriangleAlert, Unplug } from 'lucide-react';
import { type ReactNode, useEffect, useState, useSyncExternalStore } from 'react';

import type { KeyGroup } from './Keys';
import { Palette, usePaletteKey } from './Palette';
import { Tip } from './Tip';
import { engine } from './api';
import { cn } from './cn';
import { letGo } from './pressed';
import { useTheme } from './theme';

/**
 * The frame every page of the engine sits in. It fills the window and never scrolls as a whole: a header one
 * row high, and under it the page, which scrolls inside itself where it needs to.
 *
 * The header reads the same on every page, left to right: what is open, how far through it the page is, the
 * parts of the page when it has parts, then what can be done to all of it, and last the list of everything
 * (⌘K) and the keys (?). Where the window is narrow the parts take a row of their own under the rest, and
 * nothing is squeezed or cut off.
 *
 * Light or dark as the machine is. What the engine says is said at the top, in the middle, under the header:
 * clear of the controls at either side. When the engine stops answering, the frame says so over the page and
 * tries again until it is back.
 */
export function Frame({
  title,
  hint,
  progress,
  tabs,
  actions,
  onKeys,
  commands,
  serves,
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
  /** Everything the page can do, as its keys list it: what ⌘K searches. */
  commands?: KeyGroup[];
  /** The command that serves the page (`media view`), said when the engine is lost. */
  serves?: string;
  /** The page goes edge to edge, with no space around it. */
  flush?: boolean;
  children: ReactNode;
}) {
  const theme = useTheme();
  const [palette, setPalette] = useState(false);
  const reached = useSyncExternalStore(engine.subscribe, engine.reached);
  usePaletteKey(palette, commands ? setPalette : nothing);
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
          {(actions || onKeys || commands) && (
            <div className="ms-auto flex shrink-0 items-center gap-1.5" data-slot="actions">
              {actions}
              <div className="flex items-center">
                {commands && (
                  <Tip text="Everything this page can do" keys="⌘K" side="bottom">
                    <Button variant="ghost" size="icon-sm" aria-label="Everything this page can do" data-slot="palette-button" onClick={() => setPalette(true)}>
                      <Search />
                    </Button>
                  </Tip>
                )}
                {onKeys && (
                  <Tip text="Keys" keys="?" side="bottom">
                    <Button variant="ghost" size="icon-sm" aria-label="Keys" data-slot="keys-button" onClick={onKeys}>
                      <CircleHelp />
                    </Button>
                  </Tip>
                )}
              </div>
            </div>
          )}
        </header>
        <div className="relative flex min-h-0 flex-1 flex-col">
          <main
            inert={!reached}
            className={cn('flex min-h-0 flex-1 flex-col transition-opacity duration-300', !flush && 'gap-2 px-3 pt-2 pb-[max(0.5rem,env(safe-area-inset-bottom))] sm:px-4', !reached && 'opacity-40')}
          >
            {children}
          </main>
          {!reached && <Lost serves={serves} />}
        </div>
      </div>
      {commands && <Palette open={palette} onOpenChange={setPalette} groups={commands} />}
      <Toaster position="top-center" offset={{ top: 60 }} mobileOffset={{ top: 60 }} theme={theme} />
    </TooltipProvider>
  );
}

const nothing = (): void => undefined;

/**
 * The engine stopped answering: said once, calmly, over the page, which is kept as it was. It is asked again
 * every few seconds and whenever the window is come back to; when it answers the page carries on, and when it
 * was started again the page is loaded again as the new engine's.
 */
function Lost({ serves }: { serves?: string }) {
  const [asking, setAsking] = useState(false);
  const ask = async () => {
    setAsking(true);
    await engine.ask();
    setAsking(false);
  };
  useEffect(() => {
    const timer = window.setInterval(() => void engine.ask(), 3000);
    const back = () => document.visibilityState === 'visible' && void engine.ask();
    window.addEventListener('focus', back);
    document.addEventListener('visibilitychange', back);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener('focus', back);
      document.removeEventListener('visibilitychange', back);
    };
  }, []);
  return (
    <div className="absolute inset-0 z-30 flex items-center justify-center p-4" data-slot="lost">
      <div role="alert" className="pop-in flex w-full max-w-md flex-col items-center gap-2 rounded-xl border bg-popover p-6 text-center text-popover-foreground shadow-lg">
        <span className="flex size-9 items-center justify-center rounded-lg bg-warning/15 text-warning">
          <Unplug className="size-4.5" />
        </span>
        <p className="text-sm font-medium">The page lost the engine</p>
        <p className="text-sm text-pretty text-muted-foreground">
          It was stopped, or this machine slept. Nothing here is lost: what was done is already on disk.{' '}
          {serves ? (
            <>
              Start <code className="font-mono text-xs text-foreground">{serves}</code> again and the page carries on.
            </>
          ) : (
            'Start it again and the page carries on.'
          )}
        </p>
        <div className="mt-2 flex items-center gap-3">
          <Button size="sm" variant="outline" disabled={asking} onClick={() => void ask()} data-slot="lost-retry">
            {asking && <Spinner />}
            Try again
          </Button>
          <span className="text-xs text-muted-foreground">Tried every few seconds</span>
        </div>
      </div>
    </div>
  );
}

/**
 * A page that has not heard from the engine yet: the shape of what is coming (the picture, the line under it,
 * the strip), so nothing jumps when it arrives, and one line saying what is being read. `plain` is for a page
 * that is not a picture over a strip.
 */
export function Loading({ children, plain = false }: { children: ReactNode; plain?: boolean }) {
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2" role="status" data-slot="loading">
      <div className="relative flex min-h-0 flex-1 items-center justify-center">
        {!plain && <Skeleton className="absolute inset-0 rounded-lg" />}
        <span className="relative flex items-center gap-2 text-sm text-muted-foreground">
          <Spinner decorative /> {children}
        </span>
      </div>
      {!plain && (
        <>
          <div className="flex h-10 shrink-0 items-center gap-3">
            <Skeleton className="h-5 w-40 rounded-md" />
            <Skeleton className="h-5 w-56 rounded-md max-sm:hidden" />
          </div>
          <div className="flex h-[88px] shrink-0 gap-1.5 overflow-hidden border-t pt-2.5" aria-hidden>
            {Array.from({ length: 16 }, (_, n) => (
              <Skeleton key={n} className="h-[72px] w-24 shrink-0 rounded-md" />
            ))}
          </div>
        </>
      )}
    </div>
  );
}

/** A page the engine could not fill: what it said, in the middle of the page, and a way to ask again. */
export function Failed({ title = 'The engine did not answer', children, onRetry }: { title?: string; children: ReactNode; onRetry?(): void }) {
  return (
    <div className="flex min-h-0 flex-1 items-center justify-center p-4" role="alert" data-slot="failed">
      <div className="flex max-w-lg flex-col items-center gap-2 text-center">
        <span className="flex size-9 items-center justify-center rounded-lg bg-destructive/10 text-destructive">
          <TriangleAlert className="size-4.5" />
        </span>
        <p className="text-sm font-medium">{title}</p>
        <p className="text-sm break-words text-muted-foreground">{children}</p>
        {onRetry && (
          <Button size="sm" variant="outline" className="mt-2" onClick={onRetry} data-slot="failed-retry">
            Try again
          </Button>
        )}
      </div>
    </div>
  );
}
