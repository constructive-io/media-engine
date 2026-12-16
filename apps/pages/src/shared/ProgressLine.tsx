import { Progress } from '@constructive-io/ui/progress';
import type { ReactNode } from 'react';

/**
 * How far through its work a page is, in the header beside the title: a bar, the count in words (`3 of 15
 * rated`), and after it whatever the page adds (how many are left, as a way to see only those).
 */
export function ProgressLine({
  value,
  max,
  label,
  said,
  children,
}: {
  value: number;
  max: number;
  /** What the bar measures, for a screen reader. */ label: string;
  said: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div className="flex min-w-0 items-center gap-2.5 text-sm" data-slot="progress">
      <Progress value={value} max={Math.max(max, 1)} className="w-28 shrink-0 max-lg:w-16 max-sm:hidden" aria-label={label} />
      <span className="tabular truncate whitespace-nowrap text-muted-foreground" data-slot="progress-said">
        <span key={value} className="tick">
          {said}
        </span>
      </span>
      {children}
    </div>
  );
}
