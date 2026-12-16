import { Toaster } from '@constructive-io/ui/sonner';
import { TooltipProvider } from '@constructive-io/ui/tooltip';
import type { ReactNode } from 'react';

import { useTheme } from '../shared/theme';

/**
 * The frame of the review page: it fills the window and never scrolls as a whole. A header with the run, how
 * far through it the page is and what can be done to all of it; under it the cut, which is given all the room
 * there is. What the engine says is said at the top right, beside the picture and never over it.
 */
export function Frame({ title, hint, progress, actions, children }: { title: string; hint?: string; progress?: ReactNode; actions?: ReactNode; children: ReactNode }) {
  const theme = useTheme();
  return (
    <TooltipProvider>
      <div className="flex h-dvh min-h-80 flex-col overflow-hidden bg-background text-foreground">
        <header className="flex shrink-0 items-center gap-x-3 gap-y-2 border-b px-3 py-2 sm:gap-x-4 sm:px-4">
          <div className="flex min-w-0 flex-1 items-center gap-x-3 sm:gap-x-4">
            <h1 className="max-w-[28ch] min-w-0 shrink truncate text-base font-semibold max-sm:max-w-[10ch]" title={hint}>
              {title}
            </h1>
            {progress}
          </div>
          {actions && <div className="flex shrink-0 items-center gap-1.5 sm:gap-2">{actions}</div>}
        </header>
        <main className="flex min-h-0 flex-1 flex-col gap-2 px-3 pt-2 pb-[max(0.25rem,env(safe-area-inset-bottom))] sm:px-4">{children}</main>
      </div>
      <Toaster position="top-right" offset={{ top: 60, right: 16 }} mobileOffset={{ top: 56 }} theme={theme} />
    </TooltipProvider>
  );
}
