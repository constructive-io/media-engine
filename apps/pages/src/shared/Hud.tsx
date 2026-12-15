import { cn } from './cn';
import type { ComponentProps } from 'react';

/** The few numbers shown beside something while it is dragged, and gone after. */
export function Hud({ className, ...props }: ComponentProps<'div'>) {
  return (
    <div
      role="status"
      data-slot="hud"
      className={cn(
        'tabular pointer-events-none absolute z-20 rounded-md bg-foreground px-2 py-1 text-xs font-medium whitespace-nowrap text-background shadow-md',
        className,
      )}
      {...props}
    />
  );
}
