import { appendFileSync, existsSync, mkdirSync, readFileSync, rmSync, statfsSync, writeFileSync } from 'fs';
import { join } from 'path';

import type { PlaceConfig } from './config';
import { escalate } from './engine';
import { ingestDrops, item as readItem, waiting } from './inbox';
import { pool } from './db';
import { retain } from './retention';
import { routeTickets, runTriggers } from './triggers';
import { triage } from './triage';

export interface RunReport {
  seconds: number;
  produced?: Awaited<ReturnType<typeof runTriggers>>;
  routed?: Awaited<ReturnType<typeof routeTickets>>;
  dropped: number;
  triaged: number;
  discarded: number;
  escalatedNow: { key: string; decision: string; graphs: string[]; final: string }[];
  queued: number;
  retained?: Awaited<ReturnType<typeof retain>>;
  freeGb: number;
  skipped?: string;
  timings: Record<string, number>;
}

export function freeGb(path: string): number {
  const s = statfsSync(path);
  return (Number(s.bavail) * Number(s.bsize)) / 1e9;
}

/** One pass, as the schedule runs it every minute: produce, take in drops, triage, escalate a few, retain. */
export async function runOnce(place: PlaceConfig, options: { produce?: boolean; escalate?: boolean; log?: (l: string) => void } = {}): Promise<RunReport> {
  const log = options.log ?? console.log;
  const started = Date.now();
  const timings: Record<string, number> = {};
  const time = async <T>(name: string, f: () => Promise<T>): Promise<T> => { const t = Date.now(); try { return await f(); } finally { timings[name] = (Date.now() - t) / 1000; } };
  mkdirSync(place.drop, { recursive: true });
  const lock = join(place.dirs.tmp, `${place.name}.lock`);
  mkdirSync(place.dirs.tmp, { recursive: true });
  const report: RunReport = { seconds: 0, dropped: 0, triaged: 0, discarded: 0, escalatedNow: [], queued: 0, freeGb: place.store.freeGb(), timings };
  if (existsSync(lock)) {
    const pid = Number(readFileSync(lock, 'utf8'));
    let alive = false;
    try { process.kill(pid, 0); alive = true; } catch { alive = false; }
    if (alive) { report.skipped = `another run (pid ${pid}) is still going`; log(report.skipped); return report; }
  }
  writeFileSync(lock, String(process.pid));
  try {
    if (report.freeGb < place.retention.min_free_gb) {
      report.retained = await time('retain', () => retain(place));
      report.skipped = `only ${report.freeGb.toFixed(1)} GB free (needs ${place.retention.min_free_gb}): nothing new fetched`;
      log(report.skipped);
      return report;
    }
    if (options.produce !== false) {
      report.produced = await time('produce', () => runTriggers(place, Date.now() / 1000, log));
      log(`triggers: ${report.produced.tickets} new tickets (${report.produced.ran.join(', ') || 'none due'})${report.produced.later ? `, ${report.produced.later} for next run` : ''}${report.produced.failed.length ? `; ${report.produced.failed.length} not fetched yet` : ''}`);
    }
    report.dropped = (await time('drops', () => ingestDrops(place))).length;
    report.routed = await routeTickets(place);
    const items = await waiting(place, undefined, Object.keys(place.routes).filter(k => place.routes[k].triage));
    const triaged = await time('triage', () => triage(place, items));
    report.triaged = triaged.length;
    for (const t of triaged) {
      if (t.decision.decision === 'discard') report.discarded++;
      log(`  ${t.item.key} ${t.item.camera} ${t.item.at_local}: ${t.decision.decision} (${t.decision.reason})`);
    }
    if (options.escalate !== false) {
      const { rows } = await pool(place.database).query(
        "SELECT key, decision FROM media_watch.inbox WHERE status = 'queued' ORDER BY seen_at LIMIT $1", [place.escalation.max_per_run]);
      await time('escalate', async () => {
        for (const r of rows) {
          const it = await readItem(place, r.key);
          const runs = await escalate(place, it, r.decision.replace(/^escalate:/, ''), log);
          report.escalatedNow.push({ key: r.key, decision: r.decision, graphs: runs.map(x => `${x.graph}:${x.verdict}`), final: it.status });
        }
      });
    }
    report.queued = Number((await pool(place.database).query("SELECT count(*) FROM media_watch.inbox WHERE status = 'queued'")).rows[0].count);
    report.retained = await time('retain', () => retain(place));
    return report;
  } finally {
    rmSync(lock, { force: true });
    report.seconds = (Date.now() - started) / 1000;
    mkdirSync(place.dirs.logs, { recursive: true });
    appendFileSync(join(place.dirs.logs, `${place.name}.jsonl`), JSON.stringify({ at: new Date().toISOString(), ...report }) + '\n');
  }
}
