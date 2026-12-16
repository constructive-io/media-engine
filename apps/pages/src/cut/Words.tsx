import { Button } from '@constructive-io/ui/button';
import { Input } from '@constructive-io/ui/input';
import { Popover, PopoverContent, PopoverTrigger } from '@constructive-io/ui/popover';
import { EyeOff, Merge, RotateCcw } from 'lucide-react';
import { Fragment, useState } from 'react';

import { cn } from '../shared/cn';
import { wordOf } from './PieceBar';
import type { Piece } from './types';

/**
 * A line's words as the captions show them, each changed where it stands: pressed, a word opens with what it shows.
 * What is said is not changed, since the words said are what time the captions: a word shown another way is still
 * shown when it is said. The places where the framing changes sit among the words, before the word they fall at.
 */
export function Words({
  piece,
  chosen,
  onSeek,
  onShow,
  onKey,
}: {
  piece: Piece;
  /** The key being framed. */
  chosen: number | null;
  onSeek(into: number): void;
  /** Show words `first` to `last` as `shown`. */
  onShow(first: number, last: number, shown: string): Promise<unknown>;
  onKey(n: number | null): void;
}) {
  const [open, setOpen] = useState<[number, number] | null>(null);
  const [typed, setTyped] = useState('');
  const text = piece.text;
  if (!text || text.why_not)
    return (
      <div className="flex flex-col gap-1" data-slot="words">
        <p className="text-sm">{piece.words}</p>
        {text?.why_not && <p className="text-xs text-muted-foreground">These words are written in a way this page leaves as it is (a span with settings of its own, or marks it does not know): change them in the script.</p>}
      </div>
    );
  const words = text.words;
  const start = (n: number) => {
    setOpen([n, n]);
    setTyped(words[n].shown);
    // A little into the word, so the caption drawn is the one it is in.
    if (words[n].at != null) onSeek(Math.max(words[n].at!, 0) + 0.02);
  };
  const range = open ? words.slice(open[0], open[1] + 1) : [];
  const said = range.map((word) => word.said).join(' ');
  const shownNow = range.map((word) => word.shown).filter(Boolean).join(' ');
  const save = (shown: string) => {
    if (!open) return;
    const [first, last] = open;
    setOpen(null);
    if (shown.trim().replace(/\s+/g, ' ') !== shownNow || first !== last) void onShow(first, last, shown);
  };
  return (
    <p className="flex flex-wrap items-center gap-x-0.5 gap-y-1 text-sm" data-slot="words">
      {words.map((word, n) => (
        <Fragment key={`${n}-${word.said}`}>
          {text.keys
            .filter((key) => key.word === word.word && word.count > 0)
            .map((key) => (
              <KeyMark key={`k${key.n}`} said={wordOf(piece, key)} on={chosen === key.n} onClick={() => onKey(chosen === key.n ? null : key.n)} />
            ))}
          <Popover open={!!open && open[0] === n} onOpenChange={(next) => !next && setOpen(null)}>
            <PopoverTrigger
              render={
                <button
                  type="button"
                  disabled={!word.plain}
                  data-word={n}
                  title={!word.plain ? 'Written with settings of its own: change it in the script' : undefined}
                  onClick={() => start(n)}
                  className={cn(
                    'rounded px-1 py-0.5 text-left outline-none hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60',
                    open && n >= open[0] && n <= open[1] && 'bg-primary/15',
                    !word.shown && 'text-muted-foreground line-through',
                    word.shown && word.shown !== word.said && 'underline decoration-primary/60 decoration-dotted underline-offset-4',
                  )}
                />
              }
            >
              {word.shown || word.said}
            </PopoverTrigger>
            <PopoverContent align="start" className="flex w-80 flex-col gap-2.5 p-3" data-slot="word-popover">
              <div className="flex items-baseline justify-between gap-2">
                <span className="text-xs font-medium text-muted-foreground">{open && open[1] > open[0] ? `These ${open[1] - open[0] + 1} words are shown as` : 'The captions show it as'}</span>
              </div>
              <Input
                autoFocus
                size="sm"
                aria-label="What the captions show"
                value={typed}
                data-slot="word-input"
                onChange={(event) => setTyped(event.target.value)}
                onFocus={(event) => event.target.select()}
                onKeyDown={(event) => {
                  if (event.key === 'Enter') {
                    event.preventDefault();
                    save(typed);
                  }
                }}
              />
              <p className="text-xs text-muted-foreground">
                Said “{said}”. What is said stays as it is, so the caption keeps its time.
              </p>
              <div className="flex flex-wrap items-center gap-1.5">
                <Button size="xs" onClick={() => save(typed)} data-slot="word-save">
                  Show it so
                </Button>
                {shownNow !== '' && (
                  <Button size="xs" variant="outline" onClick={() => save('')} data-slot="word-hide">
                    <EyeOff />
                    No caption
                  </Button>
                )}
                {(shownNow !== said || (open && open[1] > open[0])) && (
                  <Button size="xs" variant="outline" onClick={() => (shownNow === said ? setOpen(null) : save(said))} data-slot="word-as-said">
                    <RotateCcw />
                    As it is said
                  </Button>
                )}
                {open && open[1] + 1 < words.length && words[open[1] + 1].plain && !text.keys.some((key) => key.word === words[open[1] + 1].word) && (
                  <Button
                    size="xs"
                    variant="ghost"
                    data-slot="word-more"
                    onClick={() => {
                      setOpen([open[0], open[1] + 1]);
                      if (typed === shownNow) setTyped([shownNow, words[open[1] + 1].shown].filter(Boolean).join(' '));
                    }}
                  >
                    <Merge />
                    With the next word
                  </Button>
                )}
              </div>
            </PopoverContent>
          </Popover>
        </Fragment>
      ))}
      {text.keys
        .filter((key) => !words.some((word) => word.word === key.word && word.count > 0))
        .map((key) => (
          <KeyMark key={`k${key.n}`} said={wordOf(piece, key)} on={chosen === key.n} onClick={() => onKey(chosen === key.n ? null : key.n)} />
        ))}
    </p>
  );
}

function KeyMark({ said, on, onClick }: { said: string; on: boolean; onClick(): void }) {
  return (
    <button type="button" aria-label={`The framing changes at “${said}”`} aria-pressed={on} data-slot="word-key" onClick={onClick} className="group flex size-5 items-center justify-center rounded outline-none hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring">
      <span className={cn('size-2 rotate-45 rounded-[1px] bg-primary', on && 'ring-2 ring-primary/40')} />
    </button>
  );
}
