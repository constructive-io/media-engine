#!/usr/bin/env node
import { CLI, CLIOptions, extractFirst, Inquirerer, ParsedArgs } from 'inquirerer';

import { runStoreCommand, setupStore } from './commands';
import { MediaStore } from './store';

const USAGE = `media-store <command> [--app name]      (default app: media-store; its folders are appstash's)

  setup [--yes]                      ask where data lives (optional), the cache cap, the free-disk floor; save the config
  info                               paths, free disk, and objects and bytes per bucket
  prune [--bucket b] [--dry-run]     apply every bucket's policy now: caches by size (least lately used first), data by days
  clear-cache [--bucket b]           empty the cache buckets
`;

async function main(argv: Partial<ParsedArgs>, prompter: Inquirerer) {
  const { first, newArgv: parsed } = extractFirst(argv);
  const args = parsed as Record<string, any> & { _: string[] };
  if (!first || argv.help) { console.log(USAGE); return; }
  const store = MediaStore.open((args.app as string) ?? 'media-store');
  if (first === 'setup') {
    await setupStore(store, prompter, args, Boolean(args.yes));
    console.log(`saved ${store.save()}`);
    return;
  }
  for (const line of await runStoreCommand(store, first, args as any)) console.log(line);
}

const options: Partial<CLIOptions> = { minimistOpts: { boolean: ['help', 'dry-run', 'yes'], alias: { h: 'help' } } };
new CLI(main, options).run().catch((error: Error) => { console.error(error.message); process.exit(1); });
