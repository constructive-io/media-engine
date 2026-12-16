import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from '@constructive-io/ui/empty';
import type { ReactNode } from 'react';

import { cn } from './cn';

/**
 * What a page shows where there is nothing to show: a mark, what is so in a few words, a sentence on why or
 * what to do, and the one or two things that can be done about it. It takes the room the content would.
 */
export function Blank({
  slot,
  icon,
  title,
  children,
  more,
  actions,
  footer,
  className,
}: {
  /** What a test finds it by. */ slot: string;
  icon: ReactNode;
  title: ReactNode;
  children?: ReactNode;
  /** Something to read under the sentence: a warning, a list. */ more?: ReactNode;
  actions?: ReactNode;
  /** A small line under it all. */ footer?: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn('flex min-h-0 flex-1 items-center justify-center overflow-y-auto rounded-lg border border-dashed', className)}>
      <Empty data-slot={slot}>
        <EmptyHeader>
          <EmptyMedia variant="icon">{icon}</EmptyMedia>
          <EmptyTitle>{title}</EmptyTitle>
          {children && <EmptyDescription>{children}</EmptyDescription>}
        </EmptyHeader>
        {(more || actions || footer) && (
          <EmptyContent>
            {more}
            {actions && <div className="flex flex-wrap items-center justify-center gap-2">{actions}</div>}
            {footer && <p className="text-xs text-muted-foreground">{footer}</p>}
          </EmptyContent>
        )}
      </Empty>
    </div>
  );
}
