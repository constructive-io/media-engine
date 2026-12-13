import { formatBytes } from 'appstash';
import type { Inquirerer, Question } from 'inquirerer';

import type { MediaStore } from './store';

const when = (ms?: number) => (ms ? new Date(ms).toISOString().slice(0, 16).replace('T', ' ') + 'Z' : '-');
const GB = 1024 ** 3;

/** The lines `info` prints. */
export async function infoLines(store: MediaStore): Promise<string[]> {
  const i = await store.info();
  const lines = [
    `app ${i.app} (driver ${i.driver})`, `config ${i.configFile}`, `cache  ${i.dirs.cache}`, `data   ${i.root}`,
    `disk ${i.freeGb.toFixed(1)} GB free (stops taking in below ${i.minFreeGb} GB); ${formatBytes(i.bytes)} in ${i.buckets.reduce((n, b) => n + b.objects, 0)} objects`
  ];
  for (const b of i.buckets) {
    const policy = b.policy.kind === 'cache' ? `cache, cap ${formatBytes(b.policy.capBytes)} (least lately used go)` : b.policy.retainDays ? `data, ${b.policy.retainDays} days` : 'data, kept';
    lines.push(`  ${b.bucket.padEnd(10)} ${policy.padEnd(44)} ${String(b.objects).padStart(6)} objects ${formatBytes(b.bytes).padStart(9)}  ${when(b.oldest)} .. ${when(b.newest)}`);
  }
  return lines;
}

/** The commands every consumer shares: info, prune, clear-cache. Returns the lines to print. */
export async function runStoreCommand(store: MediaStore, command: string, args: { bucket?: string; 'dry-run'?: boolean }): Promise<string[]> {
  switch (command) {
  case 'info': return infoLines(store);
  case 'prune': {
    const results = await store.prune({ bucket: args.bucket, dryRun: !!args['dry-run'] });
    return results.map(r => `${r.bucket}: ${r.dryRun ? 'would remove' : 'removed'} ${r.removed} objects, ${formatBytes(r.bytes)} (${r.why})`);
  }
  case 'clear-cache': return [`cache emptied: ${formatBytes(await store.clearCache(args.bucket))} freed`];
  default: throw new Error(`unknown storage command "${command}" (info, prune, clear-cache)`);
  }
}

/** The questions setup asks. Everything has a default; the folder override is optional. */
export function storeQuestions(store: MediaStore, useDefault = false): Question[] {
  const cfg = store.config;
  const cache = cfg.buckets.clips?.kind === 'cache' ? cfg.buckets.clips.capBytes : GB;
  return [
    { type: 'text', name: 'root', message: `Keep data buckets somewhere other than ${cfg.dirs.data}/buckets? (blank: no)`, default: cfg.root ?? '', useDefault },
    { type: 'number', name: 'cache-gb', message: 'Most the temporary cache may hold, in GB (least lately used go first)', default: Math.round((cache / GB) * 100) / 100, useDefault },
    { type: 'number', name: 'min-free-gb', message: 'Stop taking in new files when the disk has less free than (GB)', default: cfg.minFreeGb, useDefault }
  ] as Question[];
}

/** Put setup's answers into the store's config (not yet saved). */
export function applyStoreAnswers(store: MediaStore, answers: Record<string, any>): void {
  const cfg = store.config;
  const root = typeof answers.root === 'string' ? answers.root.trim() : '';
  if (root) cfg.root = root; else delete cfg.root;
  if (answers['min-free-gb'] != null) cfg.minFreeGb = Number(answers['min-free-gb']);
  if (answers['cache-gb'] != null) {
    const capBytes = Math.round(Number(answers['cache-gb']) * GB);
    for (const [name, policy] of Object.entries(cfg.buckets)) if (policy.kind === 'cache') cfg.buckets[name] = { ...policy, capBytes };
  }
}

export async function setupStore(store: MediaStore, prompter: Inquirerer, argv: Record<string, any> = {}, useDefault = false): Promise<void> {
  applyStoreAnswers(store, await prompter.prompt(argv, storeQuestions(store, useDefault)));
}
