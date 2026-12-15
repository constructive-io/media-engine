import { Button } from '@constructive-io/ui/button';
import { Kbd } from '@constructive-io/ui/kbd';
import { Tooltip, TooltipContent, TooltipTrigger } from '@constructive-io/ui/tooltip';
import { AudioLines, Check, Film, ImageOff, Star, X } from 'lucide-react';
import { type ReactElement, type ReactNode, memo, useState } from 'react';

import { cn } from '../shared/cn';
import { type FileRow, type Flag, base } from './types';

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
            className={cn(
              'rounded-sm outline-none transition-transform focus-visible:ring-2 focus-visible:ring-ring active:scale-90 disabled:opacity-50',
              size === 'sm' ? 'p-0.5' : 'p-1',
            )}
          >
            <Star
              className={cn(
                size === 'sm' ? 'size-4' : 'size-6',
                n <= stars ? 'fill-warning text-warning' : over >= n ? 'fill-warning/30 text-warning' : 'text-muted-foreground/50',
              )}
            />
          </button>
        </Tip>
      ))}
    </div>
  );
}

/** Pick and Reject, one or neither: the one that stands, clicked again, is taken back. */
export function Flags({ flag, onFlag, size = 'default', labels = true }: { flag: Flag; onFlag(flag: Flag): void; size?: 'default' | 'sm'; labels?: boolean }) {
  return (
    <div className="flex items-center gap-1.5" data-slot="flags" data-flag={flag ?? ''}>
      <Tip text={flag === 'pick' ? 'Picked. Click to take it back' : 'Pick: one to keep'} keys="P">
        <Button
          variant="outline"
          size={labels ? (size === 'sm' ? 'sm' : 'default') : 'icon-sm'}
          aria-pressed={flag === 'pick'}
          aria-label="Pick"
          data-flag="pick"
          onClick={() => onFlag(flag === 'pick' ? null : 'pick')}
          className={cn(flag === 'pick' && 'border-success! bg-success! text-white! hover:bg-success/90!')}
        >
          <Check />
          {labels && 'Pick'}
        </Button>
      </Tip>
      <Tip text={flag === 'reject' ? 'Rejected. Click to take it back' : 'Reject: one to leave out. It stays in the folder until moved to the floor'} keys="X">
        <Button
          variant={flag === 'reject' ? 'destructive' : 'outline'}
          size={labels ? (size === 'sm' ? 'sm' : 'default') : 'icon-sm'}
          aria-pressed={flag === 'reject'}
          aria-label="Reject"
          data-flag="reject"
          onClick={() => onFlag(flag === 'reject' ? null : 'reject')}
        >
          <X />
          {labels && 'Reject'}
        </Button>
      </Tip>
    </div>
  );
}

/** A file small: its picture, and over it its stars and whether it was picked or rejected. */
export const Thumb = memo(function Thumb({ file, made, current, selected }: { file: FileRow; made: string; current?: boolean; selected?: boolean }) {
  const [failed, setFailed] = useState(false);
  const picture = file.kind !== 'audio' && !failed;
  return (
    <div
      className={cn(
        'relative h-full w-full overflow-hidden rounded-md bg-black/90',
        selected ? 'ring-3 ring-primary ring-offset-1 ring-offset-background' : current && 'ring-2 ring-primary ring-offset-2 ring-offset-background',
      )}
    >
      {picture ? (
        <img
          alt=""
          loading="lazy"
          decoding="async"
          draggable={false}
          src={`/thumb?i=${file.i}&v=${made}`}
          onError={() => setFailed(true)}
          className={cn('h-full w-full object-contain', file.flag === 'reject' && 'opacity-35')}
        />
      ) : (
        <div className={cn('flex h-full w-full flex-col items-center justify-center gap-1 px-2 text-center text-white/70', file.flag === 'reject' && 'opacity-40')}>
          {file.kind === 'audio' ? <AudioLines className="size-5" /> : file.kind === 'video' ? <Film className="size-5" /> : <ImageOff className="size-5" />}
          <span className="line-clamp-2 text-[11px] leading-tight break-all">{base(file.name)}</span>
        </div>
      )}
      {file.floor && <span className="absolute top-1 left-1 rounded-sm bg-destructive px-1 text-[10px] leading-4 font-medium text-destructive-foreground">on the floor</span>}
      {file.flag && (
        <span
          className={cn(
            'absolute top-1 right-1 flex size-4.5 items-center justify-center rounded-full',
            file.flag === 'pick' ? 'bg-success text-white' : 'bg-destructive text-destructive-foreground',
          )}
          title={file.flag === 'pick' ? 'Picked' : 'Rejected'}
        >
          {file.flag === 'pick' ? <Check className="size-3" strokeWidth={3} /> : <X className="size-3" strokeWidth={3} />}
        </span>
      )}
      {(file.stars || (picture && file.kind === 'video')) && (
        <div className="absolute inset-x-0 bottom-0 flex h-5 items-center justify-between bg-gradient-to-t from-black/80 to-transparent px-1">
          <span className="flex">
            {Array.from({ length: file.stars || 0 }, (_, n) => (
              <Star key={n} className="size-3 fill-warning text-warning" />
            ))}
          </span>
          {picture && file.kind === 'video' && <Film className="size-3 text-white/80" />}
        </div>
      )}
    </div>
  );
});
