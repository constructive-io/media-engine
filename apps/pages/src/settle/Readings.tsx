import { Button } from '@constructive-io/ui/button';
import { Input } from '@constructive-io/ui/input';
import { Kbd } from '@constructive-io/ui/kbd';
import { Check, PencilLine } from 'lucide-react';
import { type ReactNode, useState } from 'react';

import { cn } from '../shared/cn';
import { type Item, apart, kindOf } from './types';

/**
 * A reading where it stands on the page: the words either side as the main reader read them, and between
 * them what this reader read, marked. The letters that differ from the other reading are marked more.
 */
export function InPlace({ item, word, other, settled }: { item: Item; word: string; other?: string; settled?: boolean }) {
  const [head, middle, tail] = other === undefined ? [word, '', ''] : apart(word, other);
  return (
    <p className="text-lg leading-8 break-words" data-slot="in-place">
      {item.before && <span className="text-muted-foreground">… {item.before} </span>}
      <mark
        data-slot="reading"
        className={cn('rounded-sm px-1 py-0.5 font-medium text-foreground box-decoration-clone', settled ? 'bg-success/25' : 'bg-warning/25', !word && 'border border-dashed border-current/40 bg-transparent font-normal italic')}
      >
        {word ? (
          <>
            {head}
            {middle && (head || tail) ? (
              <span className={cn('rounded-xs font-semibold underline decoration-2 underline-offset-4', settled ? 'bg-success/40 decoration-success' : 'bg-warning/55 decoration-warning')}>{middle}</span>
            ) : (
              middle
            )}
            {tail}
          </>
        ) : (
          'nothing here'
        )}
      </mark>
      {item.after && <span className="text-muted-foreground"> {item.after} …</span>}
    </p>
  );
}

function Reader({
  item,
  which,
  name,
  disabled,
  onPick,
}: {
  item: Item;
  which: 'main' | 'second';
  name: string;
  disabled: boolean;
  onPick(): void;
}) {
  const word = item[which];
  const chosen = kindOf(item) === which;
  const witnesses = which === 'main' ? item.for_main : item.for_second;
  return (
    <button
      type="button"
      disabled={disabled}
      aria-pressed={chosen}
      data-slot="reading-card"
      data-reading={which}
      data-chosen={chosen ? '' : undefined}
      onClick={onPick}
      className={cn(
        'group flex min-w-0 flex-1 basis-72 cursor-pointer flex-col gap-1.5 rounded-lg border bg-card px-3.5 py-3 text-left outline-none transition-colors',
        'hover:border-foreground/30 hover:bg-accent/40 focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-default',
        chosen && 'border-success! bg-success/8! ring-1 ring-success',
      )}
    >
      <span className="flex w-full items-center gap-2 text-xs">
        <Kbd>{which === 'main' ? '1' : '2'}</Kbd>
        <span className="font-semibold">{which === 'main' ? 'Main reader' : 'Second reader'}</span>
        {name && <span className="truncate font-mono text-[11px] text-muted-foreground">{name}</span>}
        <span className="grow" />
        {chosen && (
          <span className="flex shrink-0 items-center gap-1 font-medium text-success" data-slot="chosen-mark">
            <Check className="size-3.5" strokeWidth={3} />
            Settled
          </span>
        )}
      </span>
      <span className="block max-h-40 w-full overflow-y-auto">
        <InPlace item={item} word={word} other={which === 'main' ? item.second : item.main} settled={chosen} />
      </span>
      {witnesses.length > 0 && (
        <span className="text-xs text-muted-foreground" data-slot="witnesses">
          Also read this way by <span className="font-mono text-[11px]">{witnesses.join(', ')}</span>
        </span>
      )}
    </button>
  );
}

/** The place to type what the page says: it opens with the reading that stands in it, all of it selected. */
function Own({ item, disabled, onPick, onClose }: { item: Item; disabled: boolean; onPick(chosen: string): void; onClose(): void }) {
  const [typed, setTyped] = useState(() => (kindOf(item) === 'own' ? (item.chosen ?? '') : item.main || item.second));
  const said = typed.trim().split(/\s+/).filter(Boolean).join(' ');
  return (
    <div className="flex flex-col gap-2 rounded-lg border border-primary bg-card px-3.5 py-3 ring-1 ring-primary" data-slot="own-editor">
      <label htmlFor="own-words" className="flex items-center gap-2 text-xs font-semibold">
        <PencilLine className="size-3.5" />
        What the page says there
      </label>
      <div className="flex flex-wrap items-center gap-2">
        <Input
          id="own-words"
          autoFocus
          onFocus={(event) => event.currentTarget.select()}
          className="min-w-48 flex-1"
          value={typed}
          autoComplete="off"
          spellCheck={false}
          placeholder="Leave it empty when nothing is there"
          onChange={(event) => setTyped(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter') {
              event.preventDefault();
              onPick(said);
            } else if (event.key === 'Escape') {
              event.preventDefault();
              event.stopPropagation();
              onClose();
            }
          }}
        />
        <Button size="sm" data-slot="own-keep" disabled={disabled} onClick={() => onPick(said)}>
          {said ? 'Keep' : 'Keep as nothing'}
          <Kbd>Enter</Kbd>
        </Button>
        <Button size="sm" variant="ghost" data-slot="own-cancel" onClick={() => onClose()}>
          Cancel
          <Kbd>Esc</Kbd>
        </Button>
      </div>
      <div className="max-h-24 overflow-y-auto">
        <InPlace item={item} word={said} />
      </div>
    </div>
  );
}

/**
 * What the two readers read, side by side, each where it stands on the page, and under them a place to type
 * what the page says when neither is right. One is picked with a click or its key; the one that stands is
 * marked, and can be changed by picking another.
 */
export function Readings({
  item,
  readers,
  typing,
  disabled,
  onPick,
  onTyping,
}: {
  item: Item;
  readers: string[];
  typing: boolean;
  disabled: boolean;
  onPick(chosen: string): void;
  onTyping(open: boolean): void;
}) {
  const kind = kindOf(item);
  let own: ReactNode;
  if (typing) {
    own = <Own key={item.n} item={item} disabled={disabled} onPick={onPick} onClose={() => onTyping(false)} />;
  } else {
    own = (
      <button
        type="button"
        disabled={disabled}
        aria-pressed={kind === 'own'}
        data-slot="reading-card"
        data-reading="own"
        data-chosen={kind === 'own' ? '' : undefined}
        onClick={() => onTyping(true)}
        className={cn(
          'flex w-full cursor-pointer flex-col gap-1.5 rounded-lg border bg-card px-3.5 text-left outline-none transition-colors',
          'hover:border-foreground/30 hover:bg-accent/40 focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-default',
          kind === 'own' ? 'border-success! bg-success/8! py-3 ring-1 ring-success' : 'border-dashed py-2',
        )}
      >
        <span className="flex w-full items-center gap-2 text-xs">
          <Kbd>E</Kbd>
          {kind === 'own' ? (
            <span className="font-semibold">Typed by hand</span>
          ) : (
            <span className="text-muted-foreground">
              <span className="font-semibold text-foreground">Neither is right</span> · type what the page says
            </span>
          )}
          <span className="grow" />
          {kind === 'own' && (
            <span className="flex shrink-0 items-center gap-1 font-medium text-success" data-slot="chosen-mark">
              <Check className="size-3.5" strokeWidth={3} />
              Settled
            </span>
          )}
        </span>
        {kind === 'own' && (
          <span className="block max-h-40 w-full overflow-y-auto">
            <InPlace item={item} word={item.chosen ?? ''} settled />
          </span>
        )}
      </button>
    );
  }

  return (
    <div className="flex shrink-0 flex-col gap-2" data-slot="readings">
      <div className="flex flex-wrap gap-2">
        <Reader item={item} which="main" name={readers[0] ?? ''} disabled={disabled} onPick={() => onPick(item.main)} />
        <Reader item={item} which="second" name={readers[1] ?? ''} disabled={disabled} onPick={() => onPick(item.second)} />
      </div>
      {own}
    </div>
  );
}
