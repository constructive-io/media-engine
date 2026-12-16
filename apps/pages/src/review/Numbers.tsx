import { Alert, AlertDescription } from '@constructive-io/ui/alert';
import { Dialog, DialogDescription, DialogHeader, DialogPanel, DialogPopup, DialogTitle } from '@constructive-io/ui/dialog';
import { Spinner } from '@constructive-io/ui/spinner';
import { Star } from 'lucide-react';
import { type ReactNode, useEffect, useState } from 'react';

import { get, said } from '../shared/api';
import { cn } from '../shared/cn';
import { count } from '../shared/words';
import type { Group, Report } from './types';

const percent = (rate: number | null): string => (rate == null ? '–' : `${Math.round(rate * 100)}%`);

/** Keep, maybe and kill as parts of one bar. */
function Split({ row, className }: { row: { judged: number; keep: number; maybe: number; kill: number }; className?: string }) {
  if (!row.judged) return <div className={cn('h-2 rounded-full bg-muted', className)} />;
  return (
    <div className={cn('flex h-2 gap-px overflow-hidden rounded-full bg-muted', className)} role="img" aria-label={`${row.keep} kept, ${row.maybe} maybe, ${row.kill} killed`}>
      {row.keep > 0 && <div className="bg-success" style={{ flex: row.keep }} />}
      {row.maybe > 0 && <div className="bg-warning" style={{ flex: row.maybe }} />}
      {row.kill > 0 && <div className="bg-destructive" style={{ flex: row.kill }} />}
    </div>
  );
}

function Figure({ label, value, sub, children }: { label: string; value: ReactNode; sub?: ReactNode; children?: ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-1 rounded-lg border bg-card px-3 py-2.5">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="tabular text-2xl leading-tight font-semibold">{value}</div>
      {sub && <div className="tabular text-xs text-muted-foreground">{sub}</div>}
      {children}
    </div>
  );
}

function Groups({ title, groups, names }: { title: string; groups: Group[]; names?: Record<string, string> }) {
  if (!groups.length) return null;
  return (
    <section className="flex min-w-0 flex-col gap-1.5" data-slot="groups">
      <h3 className="text-xs font-medium tracking-wide text-muted-foreground uppercase">{title}</h3>
      <div className="flex flex-col gap-1.5">
        {groups.map((group) => (
          <div key={group.name} className="grid grid-cols-[minmax(0,1fr)_5rem_auto] items-center gap-x-3 text-sm">
            <span className="truncate" title={group.name}>
              {names?.[group.name] ?? group.name}
            </span>
            <Split row={group} />
            <span className="tabular w-24 text-right text-xs text-muted-foreground">
              <span className="font-medium text-foreground">{percent(group.rate)}</span> · {group.keep} of {group.judged}
            </span>
          </div>
        ))}
      </div>
    </section>
  );
}

const SAMPLES = { top: 'From the top', unsure: 'Where the score is unsure', random: 'At random', all: 'Every cut', unknown: 'Not said' };

/** What was said of the run's cuts, in numbers: the same ones `media shorts review --report` prints. */
export function Numbers({ open, onOpenChange, run }: { open: boolean; onOpenChange(open: boolean): void; run: string }) {
  const [told, setTold] = useState<Report | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  useEffect(() => {
    if (!open) return;
    setProblem(null);
    get<Report>('/api/report')
      .then(setTold)
      .catch((error) => setProblem(said(error)));
  }, [open]);

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogPopup className="sm:max-w-3xl" data-slot="numbers">
        <DialogHeader>
          <DialogTitle>The numbers</DialogTitle>
          <DialogDescription>What was said of {run}’s cuts so far. A cut counts by its last answer.</DialogDescription>
        </DialogHeader>
        <DialogPanel className="flex flex-col gap-6">
          {problem ? (
            <Alert variant="destructive">
              <AlertDescription>{problem}</AlertDescription>
            </Alert>
          ) : !told ? (
            <div className="flex items-center gap-2 py-8 text-sm text-muted-foreground">
              <Spinner /> Counting the answers
            </div>
          ) : (
            <>
              <div className="grid grid-cols-2 gap-3 md:grid-cols-4" data-slot="figures">
                <Figure label="Judged" value={told.judged.toLocaleString()} sub={`of ${count(told.cuts, 'cut')}`}>
                  <div className="mt-1 h-2 overflow-hidden rounded-full bg-muted">
                    <div className="h-full rounded-full bg-primary" style={{ width: `${told.cuts ? (100 * told.judged) / told.cuts : 0}%` }} />
                  </div>
                </Figure>
                <Figure label={`Kept, of the top ${told.top.of} by score`} value={percent(told.top.rate)} sub={told.top.judged ? `${told.top.keep} of ${told.top.judged} judged` : 'none of them judged yet'}>
                  <Split row={told.top} className="mt-1" />
                </Figure>
                <Figure label="Kept, of everything judged" value={percent(told.rate)} sub={`${told.keep} keep · ${told.maybe} maybe · ${told.kill} kill`}>
                  <Split row={told} className="mt-1" />
                </Figure>
                <Figure
                  label="Average score"
                  value={
                    <span className="flex items-baseline gap-2">
                      <span className="text-success">{told.score.keep ?? '–'}</span>
                      <span className="text-sm font-normal text-muted-foreground">vs</span>
                      <span className="text-destructive">{told.score.kill ?? '–'}</span>
                    </span>
                  }
                  sub="of what was kept, and what was killed"
                />
              </div>

              {told.judged === 0 && told.pairs.judged === 0 ? (
                <p className="rounded-lg border border-dashed px-4 py-6 text-center text-sm text-muted-foreground" data-slot="numbers-empty">
                  Nothing is judged yet. Answer a few cuts, and what the answers say of the score, the sources and the looks is shown here.
                </p>
              ) : (
                <>
                  <div className="grid gap-x-8 gap-y-6 md:grid-cols-2">
                    <Groups title="By part of the sample" groups={told.samples} names={SAMPLES} />
                    <Groups title="By source" groups={told.sources} />
                    <Groups title="By shape" groups={told.aspects} />
                    <Groups title="By look" groups={told.looks} />
                  </div>
                  <div className="grid gap-x-8 gap-y-6 md:grid-cols-2">
                    {told.reasons.length > 0 && (
                      <section className="flex flex-col gap-1.5" data-slot="reasons-given">
                        <h3 className="text-xs font-medium tracking-wide text-muted-foreground uppercase">Reasons given</h3>
                        <div className="flex flex-wrap gap-1.5">
                          {told.reasons.map(([name, n]) => (
                            <span key={name} className="flex items-center gap-1.5 rounded-full border bg-muted/40 py-0.5 ps-2.5 pe-1 text-sm">
                              {name}
                              <span className="tabular rounded-full bg-background px-1.5 text-xs text-muted-foreground">{n}</span>
                            </span>
                          ))}
                        </div>
                      </section>
                    )}
                    <section className="flex flex-col gap-1.5 text-sm" data-slot="more-numbers">
                      <h3 className="text-xs font-medium tracking-wide text-muted-foreground uppercase">Stars and pairs</h3>
                      <div className="flex items-center gap-1.5">
                        <Star className="size-4 fill-warning text-warning" />
                        {told.stars == null ? <span className="text-muted-foreground">No stars given on keeps yet</span> : <span>{told.stars} on average, on what was kept</span>}
                      </div>
                      <div className="text-muted-foreground">
                        {told.pairs.judged ? (
                          <>
                            <span className="text-foreground">{count(told.pairs.judged, 'pair')}</span> answered
                            {told.pairs.of > 0 && (
                              <>
                                : the higher score won {told.pairs.higher_score_won} of {told.pairs.of}
                              </>
                            )}
                            {told.pairs.same > 0 && <> ({told.pairs.same} called the same)</>}
                          </>
                        ) : (
                          'No pairs answered yet'
                        )}
                      </div>
                    </section>
                  </div>
                </>
              )}
              <p className="text-xs text-muted-foreground">
                The keep rate of the top {told.top.of} is the number to watch: it rises as the picking gets better. Each bar is keep, maybe, kill.
              </p>
            </>
          )}
        </DialogPanel>
      </DialogPopup>
    </Dialog>
  );
}
