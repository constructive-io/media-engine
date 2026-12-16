import { Toaster } from '@constructive-io/ui/sonner';
import { TooltipProvider } from '@constructive-io/ui/tooltip';
import type { ReactNode } from 'react';

import { useTheme } from '../shared/theme';

/**
 * The frame of a page that fills the window and never scrolls as a whole: a header, and under it the
 * conversation, which scrolls inside itself. Light or dark as the machine is, like every page of the engine.
 */
export function Frame({ title, summary, actions, children }: { title: string; summary?: ReactNode; actions?: ReactNode; children: ReactNode }) {
  const theme = useTheme();
  return (
    <TooltipProvider>
      <div className="flex h-dvh min-h-80 flex-col overflow-hidden bg-background text-foreground">
        <header className="flex shrink-0 items-center gap-x-4 border-b px-3 py-2 sm:px-4">
          <div className="flex min-w-0 flex-1 items-baseline gap-x-3">
            <h1 className="shrink-0 text-base font-semibold">{title}</h1>
            {summary && <div className="min-w-0 truncate text-sm text-muted-foreground">{summary}</div>}
          </div>
          {actions && <div className="flex shrink-0 items-center gap-1">{actions}</div>}
        </header>
        <main className="flex min-h-0 flex-1 flex-col">{children}</main>
      </div>
      <Toaster position="top-center" offset={{ top: 56 }} mobileOffset={{ top: 56 }} theme={theme} />
    </TooltipProvider>
  );
}
