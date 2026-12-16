import { Alert, AlertDescription, AlertTitle } from '@constructive-io/ui/alert';
import { Button } from '@constructive-io/ui/button';
import { Dialog, DialogDescription, DialogFooter, DialogHeader, DialogPanel, DialogPopup, DialogTitle } from '@constructive-io/ui/dialog';
import { Input } from '@constructive-io/ui/input';
import { Label } from '@constructive-io/ui/label';
import { Spinner } from '@constructive-io/ui/spinner';
import { ArrowRight, Ban, FolderSearch, TriangleAlert, Undo2 } from 'lucide-react';
import { type ReactNode, useEffect, useId, useRef, useState } from 'react';

import { post, said } from './api';
import { cn } from './cn';
import { count } from './words';

// The card every page puts up before it changes anything that is hard to take back: files moved, copied or
// sent to the Trash, a list written over. A card says, top to bottom, what will happen in a sentence, what is
// asked (where to, which ones), the files it is about, what will not happen and how to undo what will; its
// one button names what it does, and is red when files move. Nothing is done until that button is pressed.

/** What the engine says is at a path somebody typed. */
export type Where = {
  path: string | null;
  exists: boolean;
  refused: string | null;
  holds?: number;
  under?: string;
};

/** What a card says when it has done its work: the page asks again what there is, and says this in a message. */
export type Done = {
  message: string;
  description?: string;
  problems?: string[];
  reveal?: object;
  undo?: string | null;
};

/** Ask the engine what would happen, a moment after the last change to what is asked. */
export function usePreview<T>(ask: (() => Promise<T>) | null, key: string): { told: T | null; problem: string | null; busy: boolean } {
  const [state, setState] = useState<{
    told: T | null;
    problem: string | null;
    busy: boolean;
    key: string;
  }>({ told: null, problem: null, busy: false, key: '' });
  const asking = useRef(ask);
  asking.current = ask;
  useEffect(() => {
    if (!asking.current) return setState({ told: null, problem: null, busy: false, key });
    let stale = false;
    setState((was) => ({ ...was, busy: true }));
    const timer = window.setTimeout(async () => {
      try {
        const told = await asking.current!();
        if (!stale) setState({ told, problem: null, busy: false, key });
      } catch (error) {
        if (!stale) setState({ told: null, problem: said(error), busy: false, key });
      }
    }, 200);
    return () => {
      stale = true;
      window.clearTimeout(timer);
    };
  }, [key]);
  return state.key === key || state.busy ? state : { told: null, problem: null, busy: false };
}

/**
 * Where files go, or which file is meant: a path typed in, or a folder chosen in the machine's own dialog where
 * the engine can open one. What is at the path is said under it as it is typed.
 */
export function PathField({
  label,
  purpose,
  chooser: canChoose,
  asking,
  file = false,
  must = false,
  value,
  onChange,
  onWhere,
  placeholder,
  hint,
}: {
  label: string;
  /** What the folder is for, which the engine's folder dialog says over the folders (`/api/choose-folder`). */
  purpose: string;
  /** Whether the engine can open a folder dialog on this machine. */
  chooser: boolean;
  /** What is asked of `/api/where` with the path typed; `for: purpose` when not given. */
  asking?: Record<string, unknown>;
  /** A file is meant, not a folder. */
  file?: boolean;
  /** It has to be there already. */
  must?: boolean;
  value: string;
  onChange(value: string): void;
  onWhere(where: Where | null): void;
  placeholder?: string;
  /** Said under the field while nothing is typed. */
  hint?: string;
}) {
  const id = useId();
  const [choosing, setChoosing] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const typed = value.trim();
  const { told: where, busy } = usePreview<Where>(
    typed
      ? () =>
          post<Where>('/api/where', {
            to: typed,
            ...(asking ?? { for: purpose }),
          })
      : null,
    `${JSON.stringify(asking ?? purpose)}:${typed}`,
  );
  useEffect(() => onWhere(where), [where, onWhere]);
  const chooser = canChoose && !file;

  const choose = async () => {
    setChoosing(true);
    setProblem(null);
    try {
      const told = await post<{ path: string | null; unavailable: boolean }>('/api/choose-folder', { for: purpose });
      if (told.path) onChange(told.path);
      else if (told.unavailable) setProblem('This machine has no folder dialog the page can open. Type the folder’s path instead.');
    } catch (error) {
      setProblem(said(error));
    } finally {
      setChoosing(false);
    }
  };

  const thing = file ? 'file' : 'folder';
  return (
    <div className="flex flex-col gap-1.5" data-slot="path-field">
      <Label htmlFor={id}>{label}</Label>
      <div className="flex gap-2">
        <Input
          id={id}
          className="min-w-0 flex-1 font-mono text-xs"
          placeholder={placeholder ?? (file ? '~/Documents/list.jsonl' : '~/Desktop/Folder')}
          autoComplete="off"
          spellCheck={false}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          data-slot="path-input"
        />
        {chooser && (
          <Button variant="outline" onClick={() => void choose()} disabled={choosing} data-slot="choose-folder">
            {choosing ? <Spinner decorative /> : <FolderSearch />}
            Choose…
          </Button>
        )}
      </div>
      <p
        className={cn('min-h-4 text-xs break-words', where?.refused || problem ? 'text-destructive' : 'text-muted-foreground')}
        data-slot="path-said"
        data-refused={where?.refused || problem ? '' : undefined}
        aria-live="polite"
      >
        {choosing
          ? 'A folder dialog is open on this machine. It may be behind this window.'
          : problem
            ? problem
            : !typed
              ? (hint ?? `Type the ${thing}’s whole path, starting at / or ~${chooser ? ', or choose it.' : '.'}${must ? '' : ` A ${thing} that is not there yet is made.`}`)
              : busy && !where
                ? 'Looking…'
                : where?.refused
                  ? where.refused.charAt(0).toUpperCase() + where.refused.slice(1)
                  : where?.exists
                    ? file
                      ? must
                        ? `${where.path} is there.`
                        : `${where.path} is there already: it will be written over.`
                      : `${where.path} is there${where.holds ? `, with ${count(where.holds, 'thing')} in it` : ', and empty'}.`
                    : where
                      ? `${where.path} is not there yet: it will be made.`
                      : ''}
      </p>
    </div>
  );
}

/** Whether what is typed can be used: the engine has looked, and refused nothing. */
export const usable = (where: Where | null, typed: string): boolean => !!where?.path && !where.refused && typed.trim() !== '';

/** The files a card is about, in a list that scrolls: each by name, and where it goes when that is said. */
export function FileList({
  title,
  rows,
  empty,
  more = 0,
}: {
  title: string;
  rows: { name: string; to?: string; hint?: string }[];
  empty?: string;
  /** How many more there are than are listed. */ more?: number;
}) {
  const SHOWN = 400;
  return (
    <div className="flex flex-col gap-1.5" data-slot="file-list">
      <div className="text-xs font-medium text-muted-foreground">{title}</div>
      {rows.length ? (
        <ul className="max-h-40 overflow-y-auto rounded-md border bg-muted/30 px-3 py-2 font-mono text-xs leading-5" tabIndex={0}>
          {rows.slice(0, SHOWN).map((row, n) => (
            <li key={`${n}:${row.name}`} className="flex items-baseline gap-2" title={row.hint}>
              <span className={cn('min-w-0 truncate', row.to && 'max-w-[45%] shrink-0')}>{row.name}</span>
              {row.to && (
                <>
                  <ArrowRight className="size-3 shrink-0 self-center text-muted-foreground" />
                  {/* cut at its start when it is long: the end of a path is the part that says where */}
                  <span className="min-w-0 flex-1 truncate text-left text-muted-foreground [direction:rtl]" title={row.to}>
                    <bdi>{row.to}</bdi>
                  </span>
                </>
              )}
            </li>
          ))}
          {rows.length - SHOWN + more > 0 && <li className="font-sans text-muted-foreground">and {(Math.max(rows.length - SHOWN, 0) + more).toLocaleString()} more</li>}
        </ul>
      ) : (
        <p className="rounded-md border border-dashed px-3 py-2 text-xs text-muted-foreground">{empty ?? 'None.'}</p>
      )}
    </div>
  );
}

/** What will not happen, and how to undo what will. */
export function Assurances({ wont, undo }: { wont: string[]; undo?: string }) {
  return (
    <div className="flex flex-col gap-1.5 text-sm" data-slot="assurances">
      {wont.map((line) => (
        <div key={line} className="flex items-start gap-2">
          <Ban className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" />
          <span>{line}</span>
        </div>
      ))}
      {undo && (
        <div className="flex items-start gap-2">
          <Undo2 className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" />
          <span>{undo}</span>
        </div>
      )}
    </div>
  );
}

/** What will be left as it is, and why. */
export function Left({ left, title }: { left: string[]; title?: string }) {
  if (!left.length) return null;
  return (
    <Alert variant="warning" data-slot="left">
      <TriangleAlert />
      <AlertTitle>{title ?? `${count(left.length, 'file')} will stay where ${left.length === 1 ? 'it is' : 'they are'}`}</AlertTitle>
      <AlertDescription>
        <ul className="max-h-24 overflow-y-auto text-xs">
          {left.map((line) => (
            <li key={line} className="break-words">
              {line}
            </li>
          ))}
        </ul>
      </AlertDescription>
    </Alert>
  );
}

export function MovesFiles({ children }: { children: ReactNode }) {
  return (
    <Alert variant="warning" data-slot="moves-files">
      <TriangleAlert />
      <AlertTitle>This moves files on your disk</AlertTitle>
      <AlertDescription>{children}</AlertDescription>
    </Alert>
  );
}

export function FromTo({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1 text-xs" data-slot="from-to">
      {rows.map(([label, value]) => (
        <div key={label} className="contents">
          <dt className="text-muted-foreground">{label}</dt>
          <dd className="font-mono break-all">{value ?? <span className="font-sans text-muted-foreground">not chosen yet</span>}</dd>
        </div>
      ))}
    </dl>
  );
}

/** The frame every card has: what it is, what will happen, the plan, and a button that names what it does. */
export function ActionCard({
  title,
  sentence,
  moves,
  children,
  confirm,
  disabled,
  busy = false,
  problem = null,
  onConfirm,
  onClose,
  wide,
  cancel = 'Cancel',
}: {
  title: string;
  sentence: ReactNode;
  /** A move is said and coloured as the thing that changes the disk; a copy, or a word said, is not. */
  moves: boolean;
  children?: ReactNode;
  /** What the button says; null for a card that only shows. */
  confirm: string | null;
  disabled?: boolean;
  busy?: boolean;
  problem?: string | null;
  onConfirm?(): Promise<void>;
  onClose(): void;
  wide?: boolean;
  cancel?: string;
}) {
  const [doing, setDoing] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const go = async () => {
    setDoing(true);
    setFailed(null);
    try {
      await onConfirm?.();
    } catch (error) {
      setFailed(said(error));
    } finally {
      setDoing(false);
    }
  };
  return (
    <Dialog open onOpenChange={(open) => !open && !doing && onClose()}>
      <DialogPopup className={wide ? 'sm:max-w-2xl' : 'sm:max-w-xl'} data-slot="action-card">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription data-slot="sentence">{sentence}</DialogDescription>
        </DialogHeader>
        <DialogPanel className="flex flex-col gap-4">
          {children}
          {(problem || failed) && (
            <Alert variant="destructive" data-slot="refused">
              <TriangleAlert />
              <AlertTitle>{failed ? 'That was not done' : 'That cannot be done as asked'}</AlertTitle>
              <AlertDescription>{failed ?? problem}</AlertDescription>
            </Alert>
          )}
        </DialogPanel>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={doing} data-slot="cancel">
            {confirm == null ? 'Close' : cancel}
          </Button>
          {confirm != null && (
            <Button variant={moves ? 'destructive' : 'default'} onClick={() => void go()} disabled={disabled || doing || busy} data-slot="confirm">
              {(doing || busy) && <Spinner decorative />}
              {confirm}
            </Button>
          )}
        </DialogFooter>
      </DialogPopup>
    </Dialog>
  );
}

/** A path, in the letters paths are written in. */
export const Path = ({ children }: { children: ReactNode }) => <span className="font-mono text-xs break-all">{children}</span>;
