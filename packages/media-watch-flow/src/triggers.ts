import { getIngester, IngestResult, registerIngester, Ticket, TicketSink } from 'media-store';

import type { PlaceConfig, TriggerConfig } from './config';
import { pool } from './db';
import { produce } from './inbox';

/** The row a ticket becomes in the inbox. */
export const inboxSink = (place: PlaceConfig): TicketSink => ({
  async create(t: Ticket) {
    const { rowCount } = await pool(place.database).query(
      `INSERT INTO media_watch.inbox (key, camera, seen_at, source, kind, event_id, sidecar)
       VALUES ($1, $2, to_timestamp($3), $4, $5, $6, $7) ON CONFLICT DO NOTHING`,
      [t.key, t.camera ?? '', t.at, t.source, t.kind, t.eventId ?? null, t.payload]);
    return rowCount > 0;
  }
});

/** The Frigate source: the recorder's finished person events become security tickets, each with a couple of single frames. */
export function registerFrigate(place: PlaceConfig): void {
  registerIngester({
    type: 'frigate',
    ingest: async ctx => {
      const r = await produce(place, ctx.now, { sink: ctx.sink, kind: (ctx.spec.ticket_kind as string) ?? 'security', source: ctx.name });
      return { tickets: r.made, later: r.later, failed: r.failed };
    }
  });
}

export interface TriggerState { lastRun: Record<string, number> }

/** Which triggers are due now. A poll trigger is due every run; a schedule trigger once its interval has passed. */
export function dueTriggers(triggers: TriggerConfig[], state: TriggerState, now: number): TriggerConfig[] {
  return triggers.filter(t => {
    if (t.enabled === false) return false;
    if (t.kind === 'poll') return true;
    return now - (state.lastRun[t.name] ?? -Infinity) >= (t.every_s ?? 86_400);
  });
}

/** Where a ticket of this kind goes: the triage rules, or a named graph. Undefined when nothing routes it. */
export function routeOf(place: Pick<PlaceConfig, 'routes'>, kind: string): { triage: boolean; graph?: string } | undefined {
  const r = place.routes[kind];
  if (!r) return undefined;
  return r.graph ? { triage: false, graph: r.graph } : r.triage ? { triage: true } : undefined;
}

export interface TriggersReport { ran: string[]; tickets: number; later: number; failed: string[] }

async function loadState(place: PlaceConfig): Promise<TriggerState> {
  const { rows } = await pool(place.database).query("SELECT name, extract(epoch FROM at)::float8 AS at FROM media_watch.cursors WHERE name LIKE 'trigger:%'");
  return { lastRun: Object.fromEntries(rows.map(r => [r.name.slice('trigger:'.length), r.at])) };
}

/** Run every trigger that is due: each asks its source for new things (poll) or makes its own ticket (schedule). */
export async function runTriggers(place: PlaceConfig, now = Date.now() / 1000, log: (l: string) => void = () => {}): Promise<TriggersReport> {
  registerFrigate(place);
  const sink = inboxSink(place);
  const report: TriggersReport = { ran: [], tickets: 0, later: 0, failed: [] };
  const due = dueTriggers(place.triggers, await loadState(place), now);
  for (const t of due) {
    report.ran.push(t.name);
    try {
      let r: IngestResult;
      if (t.kind === 'poll') {
        const spec = place.store.config.sources[t.source ?? ''];
        if (!spec || spec.enabled === false) { log(`trigger ${t.name}: source "${t.source}" is not set up`); continue; }
        r = await getIngester(spec.type).ingest({ name: t.source!, spec: { ...spec, ticket_kind: t.ticket_kind ?? 'security' }, store: place.store, sink, now, log });
      } else {
        // A schedule trigger makes one ticket per interval; what it does is whatever its kind routes to.
        const slot = Math.floor(now / (t.every_s ?? 86_400));
        const made = await sink.create({ key: `${t.name}-${slot}`, source: `trigger:${t.name}`, kind: t.ticket_kind ?? 'schedule', at: now, payload: { trigger: t.name, at: now, stills: [] } });
        r = { tickets: made ? 1 : 0, later: 0, failed: [] };
        await pool(place.database).query(
          `INSERT INTO media_watch.cursors (name, at) VALUES ($1, to_timestamp($2))
           ON CONFLICT (name) DO UPDATE SET at = EXCLUDED.at, updated_at = now()`, [`trigger:${t.name}`, now]);
      }
      report.tickets += r.tickets; report.later += r.later; report.failed.push(...r.failed);
    } catch (error) {
      report.failed.push(`${t.name}: ${(error as Error).message}`);
    }
  }
  return report;
}

/** Tickets waiting that are not security: give each the graph its kind routes to, or fail it saying why. */
export async function routeTickets(place: PlaceConfig): Promise<{ routed: number; failed: number }> {
  const db = pool(place.database);
  const { rows } = await db.query("SELECT key, kind FROM media_watch.inbox WHERE status = 'new' ORDER BY seen_at");
  let routed = 0, failed = 0;
  for (const r of rows) {
    const route = routeOf(place, r.kind);
    if (route?.triage) continue; // the triage step takes these
    if (route?.graph) {
      await db.query("UPDATE media_watch.inbox SET status = 'queued', decision = $2, reason = $3, decided_at = now() WHERE key = $1", [r.key, `escalate:${route.graph}`, `routed by kind ${r.kind}`]);
      routed++;
    } else {
      await db.query("UPDATE media_watch.inbox SET status = 'failed', reason = $2, decided_at = now() WHERE key = $1", [r.key, `no route for kind "${r.kind}"`]);
      failed++;
    }
  }
  return { routed, failed };
}
