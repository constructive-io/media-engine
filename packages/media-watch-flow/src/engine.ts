import { readdirSync, readFileSync } from 'fs';
import { join } from 'path';

import { coreDefinitions, evaluate, uiDefinitions, validateGraph } from '@fbp/evaluator';
import type { Graph } from '@fbp/spec';

import type { PlaceConfig } from './config';
import { pool } from './db';
import { executorFor } from './exec';
import type { Item } from './inbox';
import { GraphResult, watchDefinitions } from './nodes';

export interface Escalation extends GraphResult { graph: string; seconds: number; executor: string }

export function graphNames(place: PlaceConfig): string[] {
  return readdirSync(place.graphsDir).filter(f => f.endsWith('.json')).map(f => f.slice(0, -5)).sort();
}

export function loadGraph(place: PlaceConfig, name: string): Graph & { meta?: any } {
  return JSON.parse(readFileSync(join(place.graphsDir, `${name}.json`), 'utf8'));
}

export function definitions(place: PlaceConfig, graphExecutor?: string, log: (l: string) => void = () => {}) {
  return [...coreDefinitions, ...uiDefinitions, ...watchDefinitions({ place, graphExecutor, log })];
}

/** Check a graph against the node library; returns problems, empty when it is sound. */
export function check(place: PlaceConfig, name: string): string[] {
  const graph = loadGraph(place, name);
  const problems = validateGraph(graph, { definitions: definitions(place) } as any) as any[];
  if (!graph.nodes.some(n => n.type === 'core:graphOutput')) problems.push({ message: 'no core:graphOutput node' });
  return problems.map(p => p.message ?? String(p));
}

/** Evaluate one escalation graph for an item. Only what its output pulls is run (the evaluator is lazy). */
export async function runGraph(place: PlaceConfig, name: string, item: Item, history: Escalation[] = [], log: (l: string) => void = () => {}): Promise<Escalation> {
  const graph = loadGraph(place, name);
  const started = Date.now();
  const graphExecutor = graph.meta?.executor;
  const out = graph.nodes.find(n => n.type === 'core:graphOutput');
  if (!out) throw new Error(`graph ${name} has no core:graphOutput node`);
  const result: GraphResult = await evaluate(graph, {
    definitions: definitions(place, graphExecutor, log), outputNode: out.name, outputPort: 'value', inputs: { item, history }
  });
  if (!result?.verdict) throw new Error(`graph ${name} ended without a verdict`);
  return { ...result, graph: name, seconds: (Date.now() - started) / 1000, executor: executorFor(place, graphExecutor).name };
}

/** Run an item's escalation and every graph it escalates to, writing each run to media_watch.escalations. */
export async function escalate(place: PlaceConfig, item: Item, first: string, log: (l: string) => void = console.log): Promise<Escalation[]> {
  const db = pool(place.database);
  const history: Escalation[] = [];
  let next: string | undefined = first;
  let status: 'escalated' | 'reported' | 'failed' = 'escalated';
  while (next) {
    if (history.length >= place.escalation.max_depth || history.some(h => h.graph === next)) {
      log(`  ${item.key}: not running ${next} again (depth ${history.length})`);
      break;
    }
    log(`  ${item.key}: graph ${next}`);
    const started = Date.now();
    try {
      const run = await runGraph(place, next, item, history, log);
      history.push(run);
      await db.query(
        `INSERT INTO media_watch.escalations (item, graph, depth, executor, verdict, next, reason, result, seconds)
         VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)`,
        [item.key, run.graph, history.length - 1, run.executor, run.verdict, run.next ?? null, run.reason, run, run.seconds]);
      log(`  ${item.key}: ${run.graph} -> ${run.verdict}${run.next ? ` ${run.next}` : ''} (${run.reason}; ${run.seconds.toFixed(1)} s)`);
      if (run.verdict === 'reported') status = 'reported';
      next = run.verdict === 'escalate' ? run.next : undefined;
    } catch (error) {
      const message = (error as Error).message;
      await db.query(`INSERT INTO media_watch.escalations (item, graph, depth, verdict, reason, seconds) VALUES ($1, $2, $3, 'failed', $4, $5)`,
        [item.key, next, history.length, message.slice(0, 2000), (Date.now() - started) / 1000]);
      log(`  ${item.key}: ${next} failed: ${message}`);
      status = 'failed';
      break;
    }
  }
  await db.query('UPDATE media_watch.inbox SET status = $2 WHERE key = $1', [item.key, status]);
  item.status = status;
  return history;
}
