import { Alert, AlertDescription, AlertTitle } from '@constructive-io/ui/alert';
import { Button } from '@constructive-io/ui/button';
import { ArrowDown, CircleAlert } from 'lucide-react';
import { type ReactNode, useEffect, useLayoutEffect, useRef, useState } from 'react';

import { cn } from '../shared/cn';
import { type Entry, timed } from './types';

/** How near the end counts as at the end, in pixels. */
const NEAR = 64;

/**
 * The conversation so far, newest at the bottom, kept at the bottom as it grows unless somebody has
 * scrolled back to read. `empty` is shown while nothing has been said.
 */
export function Transcript({ entries, timings, empty }: { entries: Entry[]; timings: boolean; empty: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);
  const [away, setAway] = useState(false);

  const toEnd = (smooth = false) => {
    const scrolled = box.current;
    if (scrolled) scrolled.scrollTo({ top: scrolled.scrollHeight, behavior: smooth ? 'smooth' : 'auto' });
  };
  useLayoutEffect(() => {
    if (pinned.current) toEnd();
  }, [entries, timings]);
  useEffect(() => {
    const scrolled = box.current;
    if (!scrolled) return;
    const moved = () => {
      pinned.current = scrolled.scrollHeight - scrolled.scrollTop - scrolled.clientHeight < NEAR;
      setAway(!pinned.current);
    };
    scrolled.addEventListener('scroll', moved, { passive: true });
    // A window made smaller leaves the end out of sight with nothing scrolled: it is kept in sight.
    const resized = new ResizeObserver(() => {
      if (pinned.current) scrolled.scrollTop = scrolled.scrollHeight;
    });
    resized.observe(scrolled);
    return () => {
      scrolled.removeEventListener('scroll', moved);
      resized.disconnect();
    };
  }, []);

  return (
    <div className="relative flex min-h-0 flex-1 flex-col">
      <div ref={box} className="min-h-0 flex-1 overflow-y-auto" data-slot="transcript" tabIndex={entries.length ? 0 : -1} aria-label="The conversation">
        {entries.length === 0 ? (
          <div className="flex min-h-full items-center justify-center p-4">{empty}</div>
        ) : (
          <div role="log" aria-live="polite" className="mx-auto flex w-full max-w-3xl flex-col gap-3 px-4 pt-6 pb-4 sm:px-6">
            {entries.map((entry) => (
              <Line key={entry.id} entry={entry} timings={timings} />
            ))}
          </div>
        )}
      </div>
      {away && entries.length > 0 && (
        <Button
          variant="outline"
          size="sm"
          className="absolute bottom-3 left-1/2 -translate-x-1/2 rounded-full bg-background! shadow-md hover:bg-muted!"
          data-slot="to-latest"
          onClick={() => {
            pinned.current = true;
            setAway(false);
            toEnd(true);
          }}
        >
          <ArrowDown />
          Latest
        </Button>
      )}
    </div>
  );
}

function Line({ entry, timings }: { entry: Entry; timings: boolean }) {
  if (entry.kind === 'you')
    return (
      <p data-slot="turn" data-who="you" className="max-w-[85%] self-end rounded-2xl rounded-br-md bg-primary px-3.5 py-2 text-[15px] leading-relaxed [overflow-wrap:anywhere] text-primary-foreground">
        <span className="sr-only">You: </span>
        {entry.text}
      </p>
    );
  if (entry.kind === 'it') {
    const times = timings && entry.timing ? timed(entry.timing) : [];
    return (
      <div data-slot="turn" data-who="it" className="flex max-w-[85%] flex-col gap-1 self-start">
        <p className="rounded-2xl rounded-bl-md bg-muted px-3.5 py-2 text-[15px] leading-relaxed [overflow-wrap:anywhere]">
          <span className="sr-only">It: </span>
          {entry.sentences.map((sentence, at) => (
            <span
              key={sentence.id}
              data-at={sentence.at}
              className={cn(
                'transition-colors duration-300',
                sentence.at === 'written' && 'text-muted-foreground',
                sentence.at === 'sounding' && 'rounded-sm bg-primary/15 box-decoration-clone',
                sentence.at === 'dropped' && 'text-muted-foreground/60',
              )}
            >
              {at > 0 && ' '}
              {sentence.text}
            </span>
          ))}
        </p>
        {(entry.stopped || times.length > 0) && (
          <p className="tabular flex flex-wrap gap-x-2 px-1.5 text-xs text-muted-foreground" data-slot="turn-foot">
            {entry.stopped && <span data-slot="stopped">Stopped{entry.sentences.some((sentence) => sentence.at === 'dropped') ? ' before the grey part was said' : ''}</span>}
            {entry.stopped && times.length > 0 && <span aria-hidden>·</span>}
            {times.length > 0 && <span data-slot="timing">{times.join(' · ')}</span>}
          </p>
        )}
      </div>
    );
  }
  if (entry.kind === 'trouble')
    return (
      <Alert variant="destructive" data-slot="trouble">
        <CircleAlert />
        <AlertTitle>That turn failed</AlertTitle>
        <AlertDescription className="[overflow-wrap:anywhere]">{entry.text}</AlertDescription>
      </Alert>
    );
  return (
    <div data-slot="note" className="flex items-center gap-3 py-1 text-xs text-muted-foreground">
      <span className="h-px flex-1 bg-border" />
      <span className="max-w-[75%] text-center">{entry.text}</span>
      <span className="h-px flex-1 bg-border" />
    </div>
  );
}
