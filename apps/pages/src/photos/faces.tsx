import { Button } from '@constructive-io/ui/button';
import { Popover, PopoverContent, PopoverTrigger } from '@constructive-io/ui/popover';
import { Check, EyeOff, Undo2, UserRoundX, X } from 'lucide-react';
import { type ReactElement, useState } from 'react';

import { post } from '../shared/api';
import { say } from '../shared/toasts';
import { count } from '../shared/words';
import { FaceThumb, NamePicker } from './bits';
import { refused, usePage } from './state';
import type { Face } from './types';

type Named = { named?: number; suggested?: number; renamed?: number };

/** What can be said of faces, wherever they are shown. Each says it to the engine, then has the page ask again
 * what there is; a sorted photograph renamed because of it is said in a message. */
export function useFaceActions(onChanged?: () => void) {
  const page = usePage();
  const after = async (told: Named, words?: string) => {
    if (told.renamed) say.success({ message: `${count(told.renamed, 'sorted photograph')} renamed`, description: 'Its name says who is in it, so it changed with them.' });
    else if (words) say.success({ message: words });
    onChanged?.();
    await page.refresh();
  };
  const run = async (ask: () => Promise<Named>, words?: string | ((told: Named) => string | undefined)): Promise<boolean> => {
    try {
      const told = await ask();
      await after(told, typeof words === 'function' ? words(told) : words);
      return true;
    } catch (error) {
      refused(error);
      return false;
    }
  };
  return {
    /** These faces are this person's: by their id, or with `isNew` a name nobody has yet. */
    name: (faces: string[], who: string, isNew: boolean, label: string) => run(() => post<Named>('/api/name', { faces, who, new: isNew }), isNew ? `${label} added, and named` : undefined),
    /** Nobody has said whose these are. */
    unname: (faces: string[]) => run(() => post<Named>('/api/name', { faces, who: null })),
    /** Not who it was offered to be: remembered, and never offered again. */
    refuse: (faces: string[]) => run(() => post<Named>('/api/refuse', { faces })),
    /** Not a face, or nobody to name; or with false, one after all. */
    ignore: (faces: string[], ignored = true) => run(() => post<Named>('/api/ignore', { faces, ignored })),
    /** A face the model missed, drawn by hand. */
    draw: (photo: string, box: [number, number, number, number], who: string, isNew: boolean) =>
      run(() => post<Named>('/api/draw', { photo, x: box[0], y: box[1], w: box[2], h: box[3], who, new: isNew }), 'Face marked and named'),
  };
}

/** What a face is said to be, in a few words. */
export const faceSaid = (face: Face): string => (face.ignored ? 'Set aside' : face.name ? face.name : face.suggestedName ? `${face.suggestedName}?` : face.clear ? 'Who is this?' : 'Unclear face');

/**
 * Everything that can be said of one face, where the face is: who it is, yes or no to who it was offered to be,
 * not a face at all, or nobody's after all. Whatever opens it is given as its child.
 */
export function FaceMenu({ face, onChanged, children, side = 'bottom', onOpenChange }: { face: Face; onChanged?: () => void; children: ReactElement; side?: 'top' | 'bottom' | 'left' | 'right'; onOpenChange?(open: boolean): void }) {
  const page = usePage();
  const [open, setOpenTo] = useState(false);
  const setOpen = (next: boolean) => {
    setOpenTo(next);
    onOpenChange?.(next);
  };
  const act = useFaceActions(onChanged);
  const then = (doing: Promise<boolean>) => {
    setOpen(false);
    void doing;
  };
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>{children}</PopoverTrigger>
      <PopoverContent side={side} align="start" className="flex w-72 flex-col gap-3 p-3" data-slot="face-menu">
        <div className="flex items-center gap-3">
          <FaceThumb id={face.id} className="size-12" />
          <div className="min-w-0 flex-1">
            <div className="truncate text-sm font-semibold">{face.ignored ? 'Set aside' : (face.name ?? (face.suggestedName ? `Looks like ${face.suggestedName}` : 'Nobody has said who this is'))}</div>
            <div className="text-xs text-muted-foreground">
              {face.ignored
                ? 'Not a face, or nobody to name.'
                : face.name
                  ? 'Named by a person. Pick someone else to change it.'
                  : face.suggestedName
                    ? `A suggestion${face.likeness != null ? `, ${Math.round(face.likeness * 100)}% alike` : ''}. You say whether it is.`
                    : face.clear
                      ? 'Type a name, or pick one.'
                      : 'Small, blurred or turned away: name it by hand.'}
            </div>
          </div>
        </div>
        {!face.name && !face.ignored && face.suggested && (
          <div className="flex gap-2">
            <Button size="sm" className="flex-1" data-slot="face-yes" onClick={() => then(act.name([face.id], face.suggested!, false, face.suggestedName ?? ''))}>
              <Check />
              Yes
            </Button>
            <Button size="sm" variant="outline" className="flex-1" data-slot="face-no" onClick={() => then(act.refuse([face.id]))}>
              <X />
              Not {face.suggestedName?.split(' ')[0]}
            </Button>
          </div>
        )}
        {face.ignored ? (
          <Button size="sm" variant="outline" data-slot="face-back" onClick={() => then(act.ignore([face.id], false))}>
            <Undo2 />
            It is a face to name after all
          </Button>
        ) : (
          <>
            <NamePicker names={page.names} initial={face.name ?? ''} placeholder={face.name ? 'Someone else' : 'Who is this?'} onPick={(who, isNew, label) => then(act.name([face.id], who, isNew, label))} />
            <div className="flex flex-wrap gap-1 border-t pt-2">
              <Button size="xs" variant="ghost" data-slot="face-ignore" onClick={() => then(act.ignore([face.id]))}>
                <EyeOff />
                Not a face, or nobody
              </Button>
              {face.name && (
                <Button size="xs" variant="ghost" data-slot="face-unname" onClick={() => then(act.unname([face.id]))}>
                  <UserRoundX />
                  Take the name off
                </Button>
              )}
            </div>
          </>
        )}
      </PopoverContent>
    </Popover>
  );
}
