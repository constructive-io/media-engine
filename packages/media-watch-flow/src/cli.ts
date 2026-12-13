#!/usr/bin/env node
import { readFileSync } from 'fs';

import { CLI, CLIOptions, extractFirst, Inquirerer, ParsedArgs } from 'inquirerer';
import { runStoreCommand } from 'media-store';

import { findPlace, home } from './config';
import { closeAll, pool } from './db';
import { check, escalate, graphNames, runGraph } from './engine';
import { item as readItem, produce, waiting } from './inbox';
import { migrateLegacy } from './migrate';
import { retain } from './retention';
import { runOnce } from './run';
import { setupPlace } from './setup';
import { dueTriggers, runTriggers } from './triggers';
import { triage } from './triage';

const USAGE = `media-watch-flow <command> [--config watch-flow.json]

  run                      one pass: fetch new recorder events, take in drops, triage, escalate a few, retain
  produce                  only fetch the recorder's new person events into the inbox
  triage                   only triage what is waiting (no escalations)
  escalate <key> [--graph name]   run an item's escalation (and whatever it escalates to)
  graph <name> --fixture f.json   run one escalation graph on a fixture item, on its own
  graphs                   list and check every escalation graph
  retain [--dry-run]       delete stills past their days, keep fingerprints and sidecars
  status                   counts by status and the last decisions
  setup [--yes]            ask where things are kept (folders default to appstash's own), cache cap, retention, the recorder; save them
  storage info             paths, free disk, objects and bytes per bucket
  storage prune [--bucket b] [--dry-run]   apply retention and the cache's size cap (least lately used go) now
  storage clear-cache [--bucket b]         empty the cache buckets
  storage migrate [--dry-run]              move the old data folder's objects and stills into the store, checking every file
  triggers [--run]         list the triggers, which are due, and with --run make their tickets now
`;

async function main(argv: Partial<ParsedArgs>, prompter: Inquirerer) {
  const { first, newArgv: parsed } = extractFirst(argv);
  // extractFirst's type keeps only _ and --; the flags are there all the same.
  const newArgv = parsed as Record<string, any> & { _: string[] };
  if (!first || argv.help) { console.log(USAGE); return; }
  const place = findPlace(newArgv.config as string | undefined);
  if (first === 'setup') { for (const line of await setupPlace(place, prompter, newArgv, Boolean(newArgv.yes))) console.log(line); return; }
  if (first === 'storage') {
    const sub = String(newArgv._[0] ?? 'info');
    try {
      if (sub === 'migrate') { for (const line of await migrateLegacy(place, Boolean(newArgv['dry-run']))) console.log(line); return; }
      if (sub === 'prune') {
        // The store's own policies, then what the database knows (and marks what the store removed).
        const r = await retain(place, Boolean(newArgv['dry-run']));
        console.log(`retention: ${r.items} items' stills (${r.objects} files, ${(r.bytes / 1e6).toFixed(1)} MB) past their days${newArgv['dry-run'] ? ' (dry run)' : ''}; ${r.evicted} objects gone from the cache; store: ${r.pruned.map(p => `${p.bucket} -${p.removed}`).join(', ') || 'nothing over policy'}`);
        return;
      }
      for (const line of await runStoreCommand(place.store, sub, newArgv as any)) console.log(line);
    } finally { await closeAll(); }
    return;
  }
  const db = pool(place.database);
  try {
    switch (first) {
    case 'run': {
      const r = await runOnce(place, { produce: newArgv.produce !== false, escalate: newArgv.escalate !== false });
      console.log(`run: ${r.triaged} triaged (${r.discarded} discarded, ${r.triaged - r.discarded} escalated), ${r.escalatedNow.length} escalations run, ${r.queued} still queued, ${r.freeGb.toFixed(1)} GB free, ${r.seconds.toFixed(1)} s ${JSON.stringify(r.timings)}`);
      break;
    }
    case 'produce': console.log(await produce(place)); break;
    case 'triage': {
      for (const t of await triage(place, await waiting(place))) console.log(`${t.item.key}: ${t.decision.decision} (${t.decision.reason})`);
      break;
    }
    case 'escalate': {
      const key = String(newArgv._[0]);
      const it = await readItem(place, key);
      if (!it) throw new Error(`no item ${key}`);
      const graph = (newArgv.graph as string) ?? it.decision?.replace(/^escalate:/, '');
      if (!graph) throw new Error(`${key} has no escalation; pass --graph`);
      await escalate(place, it, graph);
      break;
    }
    case 'graph': {
      const name = String(newArgv._[0]);
      const fixture = JSON.parse(readFileSync(home(String(newArgv.fixture)), 'utf8'));
      const it = { ...fixture.item, key: fixture.item.key ?? `fixture-${name}` };
      await db.query(
        `INSERT INTO media_watch.inbox (key, camera, seen_at, source, status, decision, reason, sidecar)
         VALUES ($1, $2, to_timestamp($3), 'fixture', 'queued', $4, $5, $6)
         ON CONFLICT (key) DO UPDATE SET status = 'queued', sidecar = EXCLUDED.sidecar`,
        [it.key, it.camera, it.at, `escalate:${name}`, it.reason ?? 'fixture', it]);
      if (newArgv.chain) await escalate(place, it, name);
      else {
        const r = await runGraph(place, name, it, fixture.history ?? [], console.log);
        await db.query('UPDATE media_watch.inbox SET status = $2 WHERE key = $1', [it.key, r.verdict === 'reported' ? 'reported' : 'escalated']);
        console.log(JSON.stringify({ graph: r.graph, verdict: r.verdict, next: r.next, reason: r.reason, seconds: r.seconds, facts: r.facts, package: r.package, notification: r.notification }, null, 2));
      }
      break;
    }
    case 'graphs': {
      for (const name of graphNames(place)) {
        const problems = check(place, name);
        console.log(`${name}: ${problems.length ? problems.join('; ') : 'ok'}`);
      }
      break;
    }
    case 'retain': console.log(JSON.stringify(await retain(place, Boolean(newArgv['dry-run'])))); break;
    case 'triggers': {
      const now = Date.now() / 1000;
      const due = new Set(dueTriggers(place.triggers, { lastRun: {} }, now).map(t => t.name));
      for (const t of place.triggers) console.log(`${t.name}: ${t.kind}${t.source ? ` of ${t.source}` : ''} -> ${t.ticket_kind ?? 'security'} tickets${t.enabled === false ? ' (off)' : due.has(t.name) ? ' (due)' : ''}`);
      for (const [kind, r] of Object.entries(place.routes)) console.log(`route ${kind}: ${r.graph ? `graph ${r.graph}` : r.triage ? 'triage rules' : 'none'}`);
      if (newArgv.run) console.log(JSON.stringify(await runTriggers(place, now, console.log)));
      break;
    }
    case 'status': {
      const { rows } = await db.query("SELECT kind || '/' || status AS status, count(*)::int AS n FROM media_watch.inbox GROUP BY kind, status ORDER BY 1");
      console.log(rows.map(r => `${r.status}: ${r.n}`).join(', ') || 'empty');
      const { rows: last } = await db.query("SELECT key, camera, to_char(seen_at AT TIME ZONE $1, 'MM-DD HH24:MI:SS') AS at, status, decision, reason FROM media_watch.inbox ORDER BY seen_at DESC LIMIT 15", [place.timezone]);
      for (const r of last) console.log(`  ${r.at} ${r.camera.padEnd(11)} ${r.status.padEnd(9)} ${r.decision ?? ''}  ${r.reason ?? ''}`);
      break;
    }
    default: console.log(USAGE);
    }
  } finally {
    await closeAll();
  }
}

const options: Partial<CLIOptions> = { minimistOpts: { boolean: ['help', 'dry-run', 'chain', 'yes', 'run'], alias: { h: 'help', c: 'config' } } };
new CLI(main, options).run().catch((error: Error) => { console.error(error.message); process.exit(1); });
