import { Badge } from '@constructive-io/ui/badge';
import { Button } from '@constructive-io/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuShortcut,
  DropdownMenuSub,
  DropdownMenuSubContent,
  DropdownMenuSubTrigger,
  DropdownMenuTrigger,
} from '@constructive-io/ui/dropdown-menu';
import { Kbd } from '@constructive-io/ui/kbd';
import { Popover, PopoverContent, PopoverTrigger } from '@constructive-io/ui/popover';
import { Textarea } from '@constructive-io/ui/textarea';
import { ArrowLeftToLine, ArrowRightToLine, Camera, Check, CircleAlert, CircleHelp, Crosshair, Equal, EyeOff, MessageSquareText, Pencil, Tag, UserRound, VolumeX, X } from 'lucide-react';
import { type ReactNode, useEffect, useState } from 'react';

import { cn } from '../shared/cn';
import { short } from '../shared/time';
import { Stars } from '../shared/Stars';
import { Tip } from '../shared/Tip';
import type { Aim } from './Player';
import { type Chose, type Cut, type Draft, type Fix, VERDICTS, type Verdict, person } from './types';

const TONE: Record<Verdict, { off: string; on: string; icon: ReactNode }> = {
  keep: { off: 'border-success/40 text-success hover:bg-success/10!', on: 'border-success! bg-success! text-white! hover:bg-success/90!', icon: <Check /> },
  maybe: { off: 'border-warning/50 text-warning hover:bg-warning/10!', on: 'border-warning! bg-warning! text-black! hover:bg-warning/90!', icon: <CircleHelp /> },
  kill: { off: 'border-destructive/40 text-destructive hover:bg-destructive/10!', on: 'border-destructive! bg-destructive! text-white! hover:bg-destructive/90!', icon: <X /> },
};

/** The three answers to a cut: the one that stands is filled in. */
export function Verdicts({ said, busy, onAnswer }: { said: Verdict | null; busy: boolean; onAnswer(verdict: Verdict): void }) {
  return (
    <div className="flex min-w-0 items-center gap-2 max-sm:basis-full" role="group" aria-label="Answer this cut" data-slot="verdicts" data-said={said ?? ''}>
      {(Object.keys(VERDICTS) as Verdict[]).map((verdict) => (
        <Tip key={verdict} text={said === verdict ? `${VERDICTS[verdict].done}. Press again to go on` : `${VERDICTS[verdict].name}, and on to the next`} keys={VERDICTS[verdict].key}>
          <Button
            variant="outline"
            size="lg"
            disabled={busy}
            aria-pressed={said === verdict}
            data-verdict={verdict}
            onClick={() => onAnswer(verdict)}
            className={cn('min-w-0 flex-1 gap-2 px-3 font-semibold sm:w-28 sm:flex-none', said === verdict ? TONE[verdict].on : TONE[verdict].off)}
          >
            {TONE[verdict].icon}
            {VERDICTS[verdict].name}
            <Kbd className={cn('ms-1 max-sm:hidden', said === verdict && 'border-transparent bg-black/15 text-current')}>{VERDICTS[verdict].key}</Kbd>
          </Button>
        </Tip>
      ))}
    </div>
  );
}

/** The answers to a pair: the first, the second, or neither better. */
export function Choices({ said, busy, onAnswer }: { said: Chose | null; busy: boolean; onAnswer(chose: Chose): void }) {
  const all: { chose: Chose; name: string; key: string; icon?: ReactNode }[] = [
    { chose: 'a', name: 'A is better', key: 'A' },
    { chose: 'same', name: 'The same', key: 'S', icon: <Equal /> },
    { chose: 'b', name: 'B is better', key: 'B' },
  ];
  return (
    <div className="flex min-w-0 items-center gap-2 max-sm:basis-full" role="group" aria-label="Which is better" data-slot="choices" data-said={said ?? ''}>
      {all.map((one) => (
        <Tip key={one.chose} text={`${one.name}, and on to the next pair`} keys={one.key}>
          <Button
            variant={said === one.chose ? 'default' : 'outline'}
            size="lg"
            disabled={busy}
            aria-pressed={said === one.chose}
            data-chose={one.chose}
            onClick={() => onAnswer(one.chose)}
            className={cn('min-w-0 flex-1 gap-2 px-3 font-semibold sm:flex-none', 'sm:w-36')}
          >
            {one.icon}
            <span className="truncate">{one.chose === 'same' ? <><span className="sm:hidden">Same</span><span className="max-sm:hidden">{one.name}</span></> : one.name}</span>
            <Kbd className={cn('ms-1 max-sm:hidden', said === one.chose && 'border-transparent bg-black/15 text-current')}>{one.key}</Kbd>
          </Button>
        </Tip>
      ))}
    </div>
  );
}

/** One reason for the answer, from the run's list: chosen from a small card, shown on the button once it is. */
export function Reason({
  chips,
  reason,
  open,
  onOpenChange,
  onReason,
  onEdit,
}: {
  chips: string[];
  reason: string | null;
  open: boolean;
  onOpenChange(open: boolean): void;
  onReason(reason: string | null): void;
  onEdit(): void;
}) {
  // A reason an answer was given, taken off the run's list since, is still its reason.
  const offered = reason && !chips.includes(reason) ? [reason, ...chips] : chips;
  return (
    <Popover open={open} onOpenChange={onOpenChange}>
      <Tip text={reason ? 'The reason. Click to change it' : 'One reason for the answer'} keys="W">
        <PopoverTrigger asChild>
          <Button variant={reason ? 'secondary' : 'outline'} size="sm" data-slot="reason-button" className="max-w-44 min-w-0">
            <Tag />
            <span className="truncate">{reason ?? 'Reason'}</span>
          </Button>
        </PopoverTrigger>
      </Tip>
      <PopoverContent side="top" align="end" className="flex w-[22rem] max-w-[calc(100vw-1.5rem)] flex-col gap-3" data-slot="reasons">
        <div className="flex items-baseline justify-between gap-3">
          <div className="text-sm font-medium">Why?</div>
          <div className="text-xs text-muted-foreground">One reason, kept with the answer</div>
        </div>
        <div className="flex max-h-[40vh] flex-wrap gap-1.5 overflow-y-auto" role="listbox" aria-label="Reasons">
          {offered.map((chip, n) => (
            <button
              key={chip}
              type="button"
              role="option"
              aria-selected={chip === reason}
              autoFocus={chip === reason || (!reason && n === 0)}
              data-chip={chip}
              onClick={() => {
                onReason(chip === reason ? null : chip);
                onOpenChange(false);
              }}
              className={cn(
                'rounded-full border px-2.5 py-1 text-sm outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring',
                chip === reason ? 'border-primary bg-primary text-primary-foreground' : 'bg-muted/40 hover:bg-muted',
              )}
            >
              {chip}
            </button>
          ))}
        </div>
        <div className="flex items-center justify-between gap-2 border-t pt-2">
          <Button
            variant="ghost"
            size="xs"
            data-slot="edit-reasons"
            onClick={() => {
              onOpenChange(false);
              onEdit();
            }}
          >
            <Pencil />
            Edit the reasons…
          </Button>
          {reason && (
            <Button
              variant="ghost"
              size="xs"
              data-slot="no-reason"
              onClick={() => {
                onReason(null);
                onOpenChange(false);
              }}
            >
              No reason
            </Button>
          )}
        </div>
      </PopoverContent>
    </Popover>
  );
}

/** A note with the answer, written in a small card: Enter keeps it. */
export function NoteBox({ note, open, onOpenChange, onNote }: { note: string; open: boolean; onOpenChange(open: boolean): void; onNote(note: string): void }) {
  const [typed, setTyped] = useState(note);
  useEffect(() => {
    if (open) setTyped(note);
  }, [open, note]);
  const keep = () => {
    if (typed.trim() !== note) onNote(typed.trim());
    onOpenChange(false);
  };
  return (
    <Popover
      open={open}
      onOpenChange={(next) => {
        // Closed by a click elsewhere: what was typed is kept, as it is with Enter.
        if (!next && open && typed.trim() !== note) onNote(typed.trim());
        onOpenChange(next);
      }}
    >
      <Tip text={note ? 'The note. Click to change it' : 'A note with the answer'} keys="N">
        <PopoverTrigger asChild>
          <Button variant={note ? 'secondary' : 'outline'} size="sm" data-slot="note-button" className="max-w-44 min-w-0">
            <MessageSquareText />
            <span className="truncate">{note || 'Note'}</span>
          </Button>
        </PopoverTrigger>
      </Tip>
      <PopoverContent side="top" align="end" className="flex w-[22rem] max-w-[calc(100vw-1.5rem)] flex-col gap-2" data-slot="note">
        <Textarea
          autoFocus
          rows={3}
          maxLength={2000}
          placeholder="What you want to say of this one"
          aria-label="A note with the answer"
          value={typed}
          onChange={(event) => setTyped(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey) {
              event.preventDefault();
              keep();
            }
          }}
        />
        <div className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
          <span>
            <Kbd>Enter</Kbd> keeps it · <Kbd>Esc</Kbd> leaves it as it was
          </span>
          <Button size="xs" onClick={keep} data-slot="note-keep">
            Keep
          </Button>
        </div>
      </PopoverContent>
    </Popover>
  );
}

/** What is wrong at the moment playing: a menu of the corrections, said for the moment it is opened at. */
export function Wrong({
  cut,
  open,
  onOpenChange,
  at,
  disabled,
  onFix,
  onAim,
}: {
  cut: Cut;
  open: boolean;
  onOpenChange(open: boolean): void;
  /** The moment the menu was opened at. */
  at: number | null;
  disabled?: boolean;
  onFix(what: Exclude<Fix, Aim>, should?: string | null): void;
  onAim(how: Aim): void;
}) {
  const said = cut.corrections.length;
  return (
    <DropdownMenu open={open} onOpenChange={onOpenChange}>
      <Tip text="Say what is wrong at this moment of the cut" keys="H">
        <DropdownMenuTrigger asChild>
          <Button variant="outline" size="sm" disabled={disabled} data-slot="wrong-button" aria-label="What is wrong here">
            <CircleAlert />
            <span className="max-sm:hidden">Wrong here</span>
            {said > 0 && (
              <Badge variant="warning" size="sm" className="-me-1" data-slot="wrong-count">
                {said}
              </Badge>
            )}
          </Button>
        </DropdownMenuTrigger>
      </Tip>
      <DropdownMenuContent side="top" align="end" className="w-72" data-slot="wrong-menu">
        <DropdownMenuGroup>
          <DropdownMenuLabel className="tabular">What is wrong at {short(at ?? 0)}?</DropdownMenuLabel>
          <DropdownMenuSub>
            <DropdownMenuSubTrigger data-fix="frame">
              <UserRound />
              Wrong person framed
            </DropdownMenuSubTrigger>
            <DropdownMenuSubContent className="w-56">
              <DropdownMenuLabel>Who should it have framed?</DropdownMenuLabel>
              <DropdownMenuItem onClick={() => onFix('frame', null)} data-should="">
                The one talking
              </DropdownMenuItem>
              {cut.people.length > 0 && <DropdownMenuSeparator />}
              {cut.people.map((one) => (
                <DropdownMenuItem key={one} onClick={() => onFix('frame', one)} data-should={one}>
                  {person(one)}
                </DropdownMenuItem>
              ))}
            </DropdownMenuSubContent>
          </DropdownMenuSub>
          <DropdownMenuItem onClick={() => onFix('camera')} data-fix="camera">
            <Camera />
            Wrong camera
          </DropdownMenuItem>
          <DropdownMenuItem onClick={() => onFix('sound')} data-fix="sound">
            <VolumeX />
            Bad sound
          </DropdownMenuItem>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuGroup>
          <DropdownMenuItem onClick={() => onFix('start')} data-fix="start">
            <ArrowRightToLine />
            Start later: from here
          </DropdownMenuItem>
          <DropdownMenuItem onClick={() => onFix('end')} data-fix="end">
            <ArrowLeftToLine />
            End earlier: at this point
          </DropdownMenuItem>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuGroup>
          <DropdownMenuLabel>A place in the picture</DropdownMenuLabel>
          <DropdownMenuItem onClick={() => onAim('look')} data-fix="look">
            <Crosshair />
            Look here…
            <DropdownMenuShortcut>then click</DropdownMenuShortcut>
          </DropdownMenuItem>
          <DropdownMenuItem onClick={() => onAim('away')} data-fix="away">
            <EyeOff />
            Not here…
            <DropdownMenuShortcut>then click</DropdownMenuShortcut>
          </DropdownMenuItem>
        </DropdownMenuGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** Stars, a reason and a note: what goes with an answer, in one row. */
export function With({
  draft,
  chips,
  stars = true,
  open,
  onOpen,
  onDraft,
  onEditReasons,
}: {
  draft: Draft;
  chips: string[];
  stars?: boolean;
  open: 'reason' | 'note' | null;
  onOpen(which: 'reason' | 'note' | null): void;
  onDraft(change: Partial<Draft>): void;
  onEditReasons(): void;
}) {
  return (
    <>
      {stars && <Stars stars={draft.stars ?? 0} onRate={(n) => onDraft({ stars: n || null })} />}
      <Reason chips={chips} reason={draft.reason} open={open === 'reason'} onOpenChange={(next) => onOpen(next ? 'reason' : null)} onReason={(reason) => onDraft({ reason })} onEdit={onEditReasons} />
      <NoteBox note={draft.note} open={open === 'note'} onOpenChange={(next) => onOpen(next ? 'note' : null)} onNote={(note) => onDraft({ note })} />
    </>
  );
}
