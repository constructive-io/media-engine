import { Toaster } from '@constructive-io/ui/sonner';
import { TooltipProvider } from '@constructive-io/ui/tooltip';
import type { ReactNode } from 'react';

import { useTheme } from '../shared/theme';

/**
 * The frame of a page that fills the window and never scrolls as a whole: a header, and under it what the
 * page is, which scrolls inside itself where it needs to. Light or dark as the machine is, like every page of
 * the engine; what the engine refuses is said in a toast.
 */
export function Frame({ title, hint, progress, actions, children }: { title: string; hint?: string; progress?: ReactNode; actions?: ReactNode; children: ReactNode }) {
  const theme = useTheme();
  return (
    <TooltipProvider>
      <div className="flex h-dvh min-h-80 flex-col overflow-hidden bg-background text-foreground">
        <header className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-2 border-b px-3 py-2 sm:px-4">
          <div className="flex min-w-0 flex-1 items-center gap-x-4 gap-y-1 max-sm:flex-wrap">
            <h1 className="max-w-[28ch] min-w-16 shrink truncate text-base font-semibold" title={hint}>
              {title}
            </h1>
            {progress}
          </div>
          {actions && <div className="flex flex-wrap items-center gap-1.5">{actions}</div>}
        </header>
        <main className="flex min-h-0 flex-1 flex-col gap-2 px-3 py-2 sm:px-4">{children}</main>
      </div>
      <Toaster position="top-center" offset={{ top: 56 }} mobileOffset={{ top: 56 }} theme={theme} />
    </TooltipProvider>
  );
}
