import { Toaster } from '@constructive-io/ui/sonner';
import { TooltipProvider } from '@constructive-io/ui/tooltip';
import type { ReactNode } from 'react';

import { useTheme } from '../shared/theme';

/**
 * The frame of this page, in the manner of every page of the engine: it fills the window and never scrolls as
 * a whole. Its header holds more than the others' (the parts of the page, and each part's tools), so it says
 * where each goes as the window narrows: one row where there is room, and the parts in a row of their own
 * where there is not, with nothing squeezed or cut off.
 */
export function Shell({ title, hint, progress, tabs, actions, children }: { title: string; hint?: string; progress?: ReactNode; tabs?: ReactNode; actions?: ReactNode; children: ReactNode }) {
  const theme = useTheme();
  return (
    <TooltipProvider>
      <div className="flex h-dvh min-h-80 flex-col overflow-hidden bg-background text-foreground">
        <header className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-2 border-b px-3 py-2 sm:px-4" data-slot="header">
          <div className="flex min-h-9 shrink-0 items-center gap-4">
            <h1 className="text-base font-semibold" title={hint}>
              {title}
            </h1>
            {progress}
          </div>
          {tabs && <div className="max-w-full min-w-0 overflow-x-auto max-xl:order-last max-xl:w-full">{tabs}</div>}
          {actions && <div className="ms-auto flex flex-wrap items-center justify-end gap-2">{actions}</div>}
        </header>
        <main className="flex min-h-0 flex-1 flex-col gap-2 px-3 py-2 sm:px-4">{children}</main>
      </div>
      <Toaster position="top-center" offset={{ top: 56 }} mobileOffset={{ top: 56 }} theme={theme} />
    </TooltipProvider>
  );
}
