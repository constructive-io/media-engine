import { Badge } from '@constructive-io/ui/badge';
import { Button } from '@constructive-io/ui/button';
import { ShieldAlert, TriangleAlert, Undo2, X } from 'lucide-react';
import type { ReactNode } from 'react';

import { cn } from '../shared/cn';
import { short } from '../shared/time';
import { Tip } from '../shared/Tip';
import { type Correction, type Cut, person } from './types';

const KINDS: Record<string, string> = { file: 'a recording', take: 'a take', conv: 'a script', reel: 'a reel' };
const SAMPLES: Record<string, string> = { top: 'from the top of the score', unsure: 'where the score is least sure', random: 'drawn at random', all: 'every cut, best first' };

function Section({ title, children, slot }: { title: string; children: ReactNode; slot?: string }) {
  return (
    <section className="flex flex-col gap-1.5" data-slot={slot}>
      <h3 className="text-xs font-medium tracking-wide text-muted-foreground uppercase">{title}</h3>
      {children}
    </section>
  );
}

/** A cut's title and the line of what it is: score, rank, length, shape. */
export function Headline({ cut, compact }: { cut: Cut; compact?: boolean }) {
  return (
    <div className="flex min-w-0 flex-col gap-1.5" data-slot="headline">
      <h2 className={cn('font-semibold text-balance break-words', compact ? 'line-clamp-2 text-sm' : 'text-lg leading-snug')} title={cut.title} data-slot="cut-title">
        {cut.title}
      </h2>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
        <Tip text="The engine's score, out of 100, and where that puts it among the run's cuts">
          <span className="tabular flex items-baseline gap-1" data-slot="score">
            <span className={cn('font-semibold text-foreground', compact ? 'text-sm' : 'text-base')}>{cut.score == null ? '–' : Math.round(cut.score * 10) / 10}</span>
            <span>score · #{cut.rank}</span>
          </span>
        </Tip>
        <span aria-hidden>·</span>
        <span className="tabular">{Math.round(cut.seconds ?? 0)} s</span>
        <Badge variant="outline" size="sm">
          {cut.aspect}
        </Badge>
        {cut.look !== 'none' && (
          <Badge variant="outline" size="sm">
            {cut.look}
          </Badge>
        )}
        {cut.held && (
          <Badge variant="error" size="sm">
            held back
          </Badge>
        )}
      </div>
    </div>
  );
}

/** What was said to be wrong with a cut, each to go to, each to take back. */
export function Corrections({ list, onGo, onTakeBack }: { list: Correction[]; onGo?(t: number): void; onTakeBack(one: Correction): void }) {
  if (!list.length) return null;
  return (
    <ul className="flex flex-col divide-y rounded-lg border" data-slot="corrections">
      {list.map((one) => (
        <li key={one.id} className="flex items-center gap-2 py-1 ps-2.5 pe-1 text-sm" data-correction={one.what}>
          <button
            type="button"
            disabled={one.t == null || !onGo}
            onClick={() => one.t != null && onGo?.(one.t)}
            title={one.t == null ? undefined : 'Go to that moment'}
            className="tabular w-11 shrink-0 rounded text-left text-xs text-muted-foreground outline-none enabled:hover:text-foreground enabled:hover:underline focus-visible:ring-2 focus-visible:ring-ring"
          >
            {one.t == null ? '' : short(one.t)}
          </button>
          <span className="min-w-0 flex-1 truncate">
            {one.said}
            {one.should && <span className="text-muted-foreground">: {person(one.should)}</span>}
          </span>
          <Tip text="Take it back: it is withdrawn from the cut and from its footage">
            <Button variant="ghost" size="icon-xs" aria-label={`Take back: ${one.said}`} onClick={() => onTakeBack(one)} data-slot="take-back">
              <Undo2 />
            </Button>
          </Tip>
        </li>
      ))}
    </ul>
  );
}

/**
 * Everything known of a cut, beside it: where it came from, why it was picked, what the engine's checks
 * found, what was said to be wrong, and what its script says.
 */
export function Details({ cut, onGo, onTakeBack, onClose, head }: { cut: Cut; onGo?(t: number): void; onTakeBack(one: Correction): void; onClose?(): void; head?: ReactNode }) {
  const from = [cut.source, cut.kind ? KINDS[cut.kind] ?? cut.kind : null].filter(Boolean);
  return (
    <div className="flex min-h-0 flex-col gap-4" data-slot="details" data-cut={cut.id}>
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          {head}
          <Headline cut={cut} />
        </div>
        {onClose && (
          <Tip text="Hide the details" keys="D">
            <Button variant="ghost" size="icon-sm" aria-label="Hide the details" onClick={onClose} className="-me-1 -mt-1 shrink-0 max-lg:hidden">
              <X />
            </Button>
          </Tip>
        )}
      </div>

      <Section title="From" slot="from">
        <div className="text-sm break-words">
          <span className="font-medium">{from[0]}</span>
          {from[1] && <span className="text-muted-foreground"> · {from[1]}</span>}
        </div>
        {cut.where && <div className="tabular text-xs break-words text-muted-foreground">{cut.where}</div>}
        <div className="flex flex-wrap gap-x-2 text-xs text-muted-foreground">
          <span className="font-mono">{cut.id}</span>
          {cut.sample && SAMPLES[cut.sample] && <span>· shown {SAMPLES[cut.sample]}</span>}
        </div>
      </Section>

      {cut.reasons.length > 0 && (
        <Section title="Why it was picked" slot="why">
          <ul className="flex flex-col gap-1 text-sm">
            {cut.reasons.map((reason) => (
              <li key={reason} className="break-words">
                {reason}
              </li>
            ))}
          </ul>
        </Section>
      )}

      {(cut.checks.length > 0 || cut.notes.length > 0) && (
        <Section title="What the checks found" slot="checks">
          {cut.checks.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {cut.checks.map((check) => (
                <Badge key={check} variant={check === 'held back' ? 'error' : 'warning'} size="sm">
                  {check === 'held back' ? <ShieldAlert /> : <TriangleAlert />}
                  {check}
                </Badge>
              ))}
            </div>
          )}
          {cut.notes.length > 0 && (
            <ul className="flex flex-col gap-1 text-xs text-muted-foreground">
              {cut.notes.map((note) => (
                <li key={note} className="break-words">
                  {note}
                </li>
              ))}
            </ul>
          )}
        </Section>
      )}

      {cut.corrections.length > 0 && (
        <Section title="Said to be wrong" slot="said-wrong">
          <Corrections list={cut.corrections} onGo={onGo} onTakeBack={onTakeBack} />
        </Section>
      )}

      <Section title="What it says" slot="lines">
        {cut.lines.length ? (
          <div className="flex flex-col gap-2 text-sm leading-relaxed">
            {cut.lines.map((line, n) =>
              line.text === '[cut]' && !line.who ? (
                <div key={n} className="flex items-center gap-2 text-[11px] text-muted-foreground" aria-label="A cut">
                  <span className="h-px flex-1 bg-border" />
                  cut
                  <span className="h-px flex-1 bg-border" />
                </div>
              ) : (
                <p key={n} className="break-words">
                  {line.who && <span className="me-1.5 text-xs font-semibold tracking-wide text-muted-foreground">{line.who}</span>}
                  {line.text}
                </p>
              ),
            )}
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">It has no words: a reel, or its script is not in the run’s folder.</p>
        )}
      </Section>

      {cut.sheet && cut.video && (
        <Section title="Three stills" slot="stills">
          <div className="relative overflow-hidden rounded-md bg-black/80">
            <img src={cut.sheet} alt="Three stills of the cut: a fifth, a half and four fifths in" loading="lazy" className="block w-full" />
            {onGo && (cut.seconds ?? 0) > 0 && (
              <div className="absolute inset-0 grid grid-cols-3">
                {[0.2, 0.5, 0.8].map((share) => (
                  <button
                    key={share}
                    type="button"
                    data-still={share}
                    aria-label={`Go to ${short((cut.seconds ?? 0) * share)}`}
                    title={`Go to ${short((cut.seconds ?? 0) * share)}`}
                    onClick={() => onGo((cut.seconds ?? 0) * share)}
                    className="outline-none ring-inset hover:bg-white/10 focus-visible:ring-2 focus-visible:ring-ring"
                  />
                ))}
              </div>
            )}
          </div>
        </Section>
      )}
    </div>
  );
}
