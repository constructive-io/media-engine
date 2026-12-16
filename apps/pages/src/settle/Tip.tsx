import { Kbd } from '@constructive-io/ui/kbd';
import { Tooltip, TooltipContent, TooltipTrigger } from '@constructive-io/ui/tooltip';
import type { ReactElement, ReactNode } from 'react';

/** What a control does, and the key that does the same, shown when it is pointed at or has the focus. */
export function Tip({ text, keys, side = 'top', children }: { text: ReactNode; keys?: string; side?: 'top' | 'bottom' | 'left' | 'right'; children: ReactElement }) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>{children}</TooltipTrigger>
      <TooltipContent side={side}>
        <span className="flex items-center gap-2">
          {text}
          {keys && <Kbd>{keys}</Kbd>}
        </span>
      </TooltipContent>
    </Tooltip>
  );
}
