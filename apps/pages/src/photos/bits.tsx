import { Input } from '@constructive-io/ui/input';
import { Skeleton } from '@constructive-io/ui/skeleton';
import { Check, CheckCheck, ImageOff, Pencil, UserPlus, UserRound } from 'lucide-react';
import { type ReactNode, memo, useEffect, useMemo, useRef, useState } from 'react';

import { cn } from '../shared/cn';
import { type Name, type Row, faceOf, guessed, thumb } from './types';

/** A photograph small: its picture, when it was taken, how many of its faces are still to name, and whether it is
 * done or sorted. */
export const Tile = memo(function Tile({ row, current, selected, label = true }: { row: Row | undefined; current?: boolean; selected?: boolean; label?: boolean }) {
  const [failed, setFailed] = useState(false);
  useEffect(() => setFailed(false), [row?.id]);
  return (
    <div
      className={cn(
        'relative h-full w-full overflow-hidden rounded-md bg-muted',
        selected ? 'ring-3 ring-primary ring-offset-1 ring-offset-background' : current && 'ring-2 ring-primary ring-offset-2 ring-offset-background',
      )}
    >
      {!row ? (
        <Skeleton className="h-full w-full rounded-none" />
      ) : failed ? (
        <div className="flex h-full w-full flex-col items-center justify-center gap-1 bg-black/90 px-2 text-center text-white/70" title="The file could not be read: it may have been moved or removed">
          <ImageOff className="size-5" />
          <span className="line-clamp-2 text-[11px] leading-tight break-all">{row.name}</span>
        </div>
      ) : (
        <img alt="" loading="lazy" decoding="async" draggable={false} src={thumb(row.id)} onError={() => setFailed(true)} className="h-full w-full bg-black/90 object-cover" />
      )}
      {row && row.unnamed > 0 && (
        <span className="tabular absolute top-1 left-1 flex h-4.5 min-w-4.5 items-center justify-center rounded-full bg-warning px-1 text-[11px] leading-none font-semibold text-black" title={`${row.unnamed} ${row.unnamed === 1 ? 'face' : 'faces'} to name`}>
          {row.unnamed}
        </span>
      )}
      {row && (row.sorted || row.done) && (
        <span
          className={cn('absolute top-1 right-1 flex size-4.5 items-center justify-center rounded-full', row.sorted ? 'bg-success text-white' : 'bg-black/60 text-white ring-1 ring-white/70')}
          title={row.sorted ? 'Sorted' : 'Done, not sorted yet'}
        >
          {row.sorted ? <CheckCheck className="size-3" strokeWidth={3} /> : <Check className="size-3" strokeWidth={3} />}
        </span>
      )}
      {row && label && (
        <div className="absolute inset-x-0 bottom-0 flex h-6 items-end bg-gradient-to-t from-black/75 to-transparent px-1.5 pb-0.5">
          <span className={cn('tabular truncate text-[11px] leading-4 text-white', guessed(row) && 'text-white/70 italic')}>{row.date ? `${row.date}${guessed(row) ? '?' : ''}` : 'undated'}</span>
        </div>
      )}
    </div>
  );
});

/** A face cut out of its photograph. */
export function FaceThumb({ id, className, round = false }: { id: string | null; className?: string; round?: boolean }) {
  const [failed, setFailed] = useState(false);
  if (!id || failed)
    return (
      <span className={cn('flex shrink-0 items-center justify-center bg-muted text-muted-foreground', round ? 'rounded-full' : 'rounded-md', className)}>
        <UserRound className="size-1/2" />
      </span>
    );
  return <img alt="" loading="lazy" decoding="async" draggable={false} src={faceOf(id)} onError={() => setFailed(true)} className={cn('shrink-0 bg-muted object-cover', round ? 'rounded-full' : 'rounded-md', className)} />;
}

/**
 * Who a face is: a name typed, and the people it could be under it. Enter takes the one lit; a name nobody has
 * yet is offered as someone new, in a row of its own, so nobody is added by a slip of the keys.
 */
export function NamePicker({
  names,
  initial = '',
  placeholder = 'Who is this?',
  onPick,
  rows = 6,
}: {
  names: Name[];
  initial?: string;
  placeholder?: string;
  /** `who` is the person's id, or with `isNew` the name of someone to add; `label` is the name, to say. */
  onPick(who: string, isNew: boolean, label: string): void;
  rows?: number;
}) {
  const [text, setText] = useState(initial);
  const [lit, setLit] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const typed = text.trim();
  const found = useMemo(() => {
    const word = typed.toLowerCase();
    const matching = names.filter((one) => !word || one.name.toLowerCase().includes(word));
    const rank = (one: Name) => (one.name.toLowerCase() === word ? 0 : one.name.toLowerCase().startsWith(word) ? 1 : one.name.toLowerCase().split(/\s+/).some((part) => part.startsWith(word)) ? 2 : 3);
    return [...matching].sort((a, b) => rank(a) - rank(b) || b.faces - a.faces || a.name.localeCompare(b.name)).slice(0, rows);
  }, [names, typed, rows]);
  const exact = names.some((one) => one.name.toLowerCase() === typed.toLowerCase());
  const options: { key: string; who: string; isNew: boolean; label: string; faces?: number }[] = [
    ...found.map((one) => ({ key: one.id, who: one.id, isNew: false, label: one.name, faces: one.faces })),
    ...(typed && !exact ? [{ key: 'new', who: typed, isNew: true, label: typed }] : []),
  ];
  useEffect(() => setLit(0), [typed]);
  useEffect(() => {
    // After the popover has taken the focus for itself.
    const timer = window.setTimeout(() => {
      input.current?.focus();
      input.current?.select();
    }, 30);
    return () => window.clearTimeout(timer);
  }, []);
  const pick = (index: number) => {
    const one = options[index];
    if (one) onPick(one.who, one.isNew, one.label);
  };
  return (
    <div className="flex flex-col gap-1.5" data-slot="name-picker">
      <Input
        ref={input}
        size="sm"
        placeholder={placeholder}
        aria-label={placeholder}
        autoComplete="off"
        spellCheck={false}
        value={text}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
            event.preventDefault();
            setLit((was) => (options.length ? (was + (event.key === 'ArrowDown' ? 1 : -1) + options.length) % options.length : 0));
          } else if (event.key === 'Enter') {
            event.preventDefault();
            pick(lit);
          }
        }}
      />
      <ul role="listbox" aria-label="People" className="flex flex-col">
        {options.map((one, index) => (
          <li key={one.key} role="option" aria-selected={index === lit}>
            <button
              type="button"
              tabIndex={-1}
              data-name={one.isNew ? 'new' : one.label}
              onMouseEnter={() => setLit(index)}
              onClick={() => pick(index)}
              className={cn('flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm outline-none', index === lit && 'bg-accent text-accent-foreground')}
            >
              {one.isNew ? <UserPlus className="size-4 shrink-0 text-muted-foreground" /> : <UserRound className="size-4 shrink-0 text-muted-foreground" />}
              <span className="min-w-0 flex-1 truncate">{one.isNew ? <>Add “{one.label}” as someone new</> : one.label}</span>
              {!one.isNew && <span className="tabular shrink-0 text-xs text-muted-foreground">{one.faces ? one.faces.toLocaleString() : ''}</span>}
            </button>
          </li>
        ))}
        {!options.length && <li className="px-2 py-1.5 text-xs text-muted-foreground">Nobody is named yet. Type a name to add someone.</li>}
      </ul>
    </div>
  );
}

/** Words that are changed where they stand: clicked, they are a field; Enter keeps what is typed, Esc lets it go. */
export function Editable({ value, placeholder, label, onSave, className, mono }: { value: string; placeholder?: string; label: string; onSave(value: string): Promise<unknown> | void; className?: string; mono?: boolean }) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(value);
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    if (!editing) setText(value);
  }, [value, editing]);
  const keep = async () => {
    if (saving) return;
    if (text.trim() === value.trim()) return setEditing(false);
    setSaving(true);
    try {
      await onSave(text.trim());
    } finally {
      setSaving(false);
      setEditing(false);
    }
  };
  if (editing)
    return (
      <Input
        size="sm"
        autoFocus
        aria-label={label}
        autoComplete="off"
        spellCheck={false}
        disabled={saving}
        value={text}
        placeholder={placeholder}
        className={cn('h-8', mono && 'font-mono text-xs', className)}
        onChange={(event) => setText(event.target.value)}
        onFocus={(event) => event.currentTarget.select()}
        onBlur={() => void keep()}
        onKeyDown={(event) => {
          if (event.key === 'Enter') {
            event.preventDefault();
            void keep();
          } else if (event.key === 'Escape') {
            event.preventDefault();
            event.stopPropagation();
            setText(value);
            setEditing(false);
          }
        }}
      />
    );
  return (
    <button
      type="button"
      aria-label={`${label}: ${value || placeholder || 'not set'}. Click to change`}
      title="Click to change"
      data-slot="editable"
      onClick={() => setEditing(true)}
      className={cn('group/edit -mx-1.5 flex h-8 min-w-0 items-center gap-1.5 rounded-md px-1.5 text-left outline-none hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring', mono && 'font-mono text-xs', className)}
    >
      <span className={cn('min-w-0 truncate', !value && 'text-muted-foreground')}>{value || placeholder}</span>
      <Pencil className="size-3 shrink-0 text-muted-foreground opacity-0 group-hover/edit:opacity-100 group-focus-visible/edit:opacity-100" />
    </button>
  );
}

/** A count beside a word in a menu, at its end. */
export const Count = ({ children }: { children: ReactNode }) => <span className="tabular ms-auto shrink-0 ps-3 text-xs whitespace-nowrap text-muted-foreground">{children}</span>;
