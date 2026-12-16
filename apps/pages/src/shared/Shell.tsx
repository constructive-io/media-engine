import { Toaster } from '@constructive-io/ui/sonner';
import { TooltipProvider } from '@constructive-io/ui/tooltip';
import type { ReactNode } from 'react';

import { useTheme } from './theme';

/**
 * The frame every page of the engine sits in: what it is and a line about it on the left, what can be
 * done to all of it on the right, the page under them. Light or dark as the machine is; what the engine
 * refuses is said in a toast.
 */
export function Shell({ title, summary, actions, children }: { title: string; summary?: ReactNode; actions?: ReactNode; children: ReactNode }) {
  const theme = useTheme();
  return (
    <TooltipProvider>
      <div className="flex min-h-screen flex-col bg-background text-foreground">
        <header className="sticky top-0 z-30 border-b bg-background/95 backdrop-blur">
          <div className="mx-auto flex w-full max-w-[1400px] flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3 sm:px-6">
            <div className="min-w-0 flex-1">
              <h1 className="truncate text-base font-semibold">{title}</h1>
              {summary && <p className="truncate text-sm text-muted-foreground">{summary}</p>}
            </div>
            {actions && <div className="flex items-center gap-2">{actions}</div>}
          </div>
        </header>
        <main className="mx-auto w-full max-w-[1400px] flex-1 px-4 py-5 sm:px-6">{children}</main>
      </div>
      <Toaster position="bottom-center" theme={theme} />
    </TooltipProvider>
  );
}
