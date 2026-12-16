import { Button } from '@constructive-io/ui/button';
import { AudioLines, Check, Film, ImageOff, Star, X } from 'lucide-react';
import { memo, useState } from 'react';

import { CURRENT_RING, SELECTED_RING } from '../shared/Filmstrip';
import { useChanged } from '../shared/changed';
import { Tip } from '../shared/Tip';
import { cn } from '../shared/cn';
import { type FileRow, type Flag, base } from './types';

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
  // A mark that has just landed (a pick, a reject, stars) says so with a small movement; one that was there does not.
  const flagged = useChanged(file.flag ?? null, file.name);
  const starred = useChanged(file.stars || 0, file.name);
  return (
    <div className={cn('stage relative h-full w-full overflow-hidden rounded-md transition-shadow duration-150', selected ? SELECTED_RING : current && CURRENT_RING)}>
      {picture ? (
        <img
          alt=""
          loading="lazy"
          decoding="async"
          draggable={false}
          src={`/thumb?i=${file.i}&v=${made}`}
          onError={() => setFailed(true)}
          className={cn('h-full w-full object-contain transition-opacity duration-200', file.flag === 'reject' && 'opacity-35')}
        />
      ) : (
        <div className={cn('flex h-full w-full flex-col items-center justify-center gap-1 px-2 text-center opacity-70', file.flag === 'reject' && 'opacity-40')}>
          {file.kind === 'audio' ? <AudioLines className="size-5" /> : file.kind === 'video' ? <Film className="size-5" /> : <ImageOff className="size-5" />}
          <span className="line-clamp-2 text-[11px] leading-tight break-all">{base(file.name)}</span>
        </div>
      )}
      {file.floor && <span className="absolute top-1 left-1 rounded-sm bg-destructive px-1 text-[10px] leading-4 font-medium text-destructive-foreground">on the floor</span>}
      {file.flag && (
        <span
          key={flagged}
          className={cn(
            'absolute top-1 right-1 flex size-4.5 items-center justify-center rounded-full',
            flagged > 0 && 'mark-pop',
            file.flag === 'pick' ? 'bg-success text-white' : 'bg-destructive text-destructive-foreground',
          )}
          title={file.flag === 'pick' ? 'Picked' : 'Rejected'}
        >
          {file.flag === 'pick' ? <Check className="size-3" strokeWidth={3} /> : <X className="size-3" strokeWidth={3} />}
        </span>
      )}
      {(file.stars || (picture && file.kind === 'video')) && (
        <div className="absolute inset-x-0 bottom-0 flex h-5 items-center justify-between bg-gradient-to-t from-black/80 to-transparent px-1">
          <span key={starred} className={cn('flex origin-left', starred > 0 && 'mark-pop')}>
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
