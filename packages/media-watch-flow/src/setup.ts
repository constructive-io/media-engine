import type { Inquirerer, Question } from 'inquirerer';
import { setupStore } from 'media-store';

import { CONSUMER, PlaceConfig } from './config';

export const sshVia = (host: string, container: string) =>
  host ? ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=20', host, 'docker', 'exec', container, 'curl', '-s'] : [];

/** Read the host alias and container back out of a `via` command, for setup's defaults. */
export function viaParts(via: string[]): { host: string; container: string } {
  const d = via.indexOf('docker');
  const e = via.indexOf('exec');
  return { host: d > 0 ? via[d - 1] : '', container: e >= 0 ? via[e + 1] ?? 'frigate' : 'frigate' };
}

/**
 * `watch-flow setup`: ask for the store's settings (data folder override, cache cap, free-disk floor) and this tool's
 * (how long stills are kept, the recorder), then save them as the store's config under appstash's config folder.
 * Every question has a default, so `--yes` accepts the lot and the folders stay where appstash puts them.
 */
export async function setupPlace(place: PlaceConfig, prompter: Inquirerer, argv: Record<string, any> = {}, yes = false): Promise<string[]> {
  const store = place.store;
  await setupStore(store, prompter, argv, yes);
  const { host, container } = viaParts(place.frigate.via);
  const questions = [
    { type: 'number', name: 'discard-days', message: 'Keep stills of thrown-out events for how many days?', default: place.retention.discarded_days, useDefault: yes },
    { type: 'number', name: 'escalated-days', message: 'Keep stills and clips of escalated events for how many days?', default: place.retention.escalated_days, useDefault: yes },
    { type: 'text', name: 'frigate-host', message: 'SSH host alias that reaches the Frigate machine (blank: Frigate is on this machine)', default: host, useDefault: yes },
    { type: 'text', name: 'frigate-container', message: 'Frigate container name', default: container, useDefault: yes },
    { type: 'text', name: 'frigate-url', message: "Frigate's API address, as the Frigate machine sees it", default: place.frigate.url, useDefault: yes }
  ] as Question[];
  const a = await prompter.prompt(argv, questions);
  const discarded = Number(a['discard-days']);
  const escalated = Number(a['escalated-days']);
  store.config.extra = { ...store.config.extra, [CONSUMER]: { ...store.config.extra?.[CONSUMER], retention: { discarded_days: discarded, escalated_days: escalated } } };
  const inbox = store.config.buckets.inbox;
  if (inbox?.kind === 'data') store.config.buckets.inbox = { ...inbox, retainDays: escalated };
  store.config.sources.frigate = { ...store.config.sources.frigate, type: 'frigate', url: String(a['frigate-url']), via: sshVia(String(a['frigate-host'] ?? '').trim(), String(a['frigate-container']).trim() || 'frigate') };
  const file = store.save();
  return [
    `saved ${file}`,
    `data  ${store.config.root ?? store.config.dirs.data + '/buckets'}`, `cache ${store.config.dirs.cache}`,
    `keep thrown-out stills ${discarded} days, escalated ${escalated}; stop taking in below ${store.config.minFreeGb} GB free`,
    `recorder: ${store.config.sources.frigate.via && (store.config.sources.frigate.via as string[]).length ? 'over ssh ' + (a['frigate-host'] as string) : 'local'} (${a['frigate-url']})`
  ];
}
