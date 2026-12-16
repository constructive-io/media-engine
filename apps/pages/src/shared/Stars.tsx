import { Star } from 'lucide-react';
import { useState } from 'react';

import { Tip } from './Tip';
import { cn } from './cn';

/** Five stars to click. The one that stands, clicked again, takes them back. */
export function Stars({ stars, onRate, size = 'default', disabled }: { stars: number; onRate(stars: number): void; size?: 'default' | 'sm'; disabled?: boolean }) {
  const [over, setOver] = useState(0);
  return (
    <div className="flex items-center" role="group" aria-label={stars ? `${stars} of 5 stars` : 'No stars yet'} data-slot="stars" data-stars={stars} onMouseLeave={() => setOver(0)}>
      {[1, 2, 3, 4, 5].map((n) => (
        <Tip key={n} text={n === stars ? 'Take the stars back' : `${n} star${n > 1 ? 's' : ''}`} keys={n === stars ? '0' : String(n)}>
          <button
            type="button"
            disabled={disabled}
            aria-label={`${n} star${n > 1 ? 's' : ''}`}
            aria-pressed={n === stars}
            data-star={n}
            onMouseEnter={() => setOver(n)}
            onClick={() => onRate(n === stars ? 0 : n)}
            className={cn('rounded-sm outline-none transition-transform focus-visible:ring-2 focus-visible:ring-ring active:scale-90 disabled:opacity-50', size === 'sm' ? 'p-0.5' : 'p-1')}
          >
            <Star className={cn(size === 'sm' ? 'size-4' : 'size-6', n <= stars ? 'fill-warning text-warning' : over >= n ? 'fill-warning/30 text-warning' : 'text-muted-foreground/50')} />
          </button>
        </Tip>
      ))}
    </div>
  );
}
