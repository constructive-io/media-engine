import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'fs';
import { tmpdir } from 'os';
import { join } from 'path';

import { Inquirerer } from 'inquirerer';
import { configPath } from 'media-store';

import { loadPlace } from '../src/config';
import { setupPlace, sshVia, viaParts } from '../src/setup';
import { bucketOf } from '../src/store';
import { dueTriggers, routeOf } from '../src/triggers';

let base: string;
let file: string;
beforeEach(() => {
  base = mkdtempSync(join(tmpdir(), 'watch-flow-'));
  mkdirSync(join(base, 'graphs'));
  writeFileSync(join(base, 'cameras.json'), JSON.stringify({ cameras: [{ slug: 'lobby', frigate: 'hallway' }] }));
  writeFileSync(join(base, 'topology.json'), JSON.stringify({ links: [] }));
  writeFileSync(join(base, 'rules.json'), JSON.stringify({ triage: { rules: [] } }));
  file = join(base, 'watch-flow.json');
  writeFileSync(file, JSON.stringify({
    name: 'test-place', app: `watch-flow-test-${process.pid}`, database: 'postgres://nowhere/none',
    retention: { discarded_days: 3, escalated_days: 14, min_free_gb: 5 },
    frigate: { url: 'http://127.0.0.1:5000', via: sshVia('alias', 'frigate') }
  }));
});
afterEach(() => rmSync(base, { recursive: true, force: true }));

describe('storage in the place', () => {
  it('keeps everything in appstash folders and writes the config Python reads', () => {
    const place = loadPlace(file, { baseDir: base });
    expect(place.store.config.dirs.data.startsWith(base)).toBe(true);
    expect(place.drop).toBe(join(place.store.config.dirs.data, 'drop'));
    const saved = JSON.parse(readFileSync(configPath(place.store.config), 'utf8'));
    expect(saved.buckets.clips.kind).toBe('cache');
    expect(saved.sources.frigate.type).toBe('frigate');
    expect(place.retention).toEqual({ discarded_days: 3, escalated_days: 14, min_free_gb: 5 });
  });
  it('routes object keys to buckets', () => {
    expect(bucketOf('items/k/a.jpg')).toBe('inbox');
    expect(bucketOf('clips/k/a.mp4')).toBe('clips');
    expect(bucketOf('incidents/k/summary.md')).toBe('incidents');
  });
  it('setup saves answers through the store and the next load reads them', async () => {
    const place = loadPlace(file, { baseDir: base });
    const prompter = new Inquirerer({ noTty: true, useDefaults: true });
    const lines = await setupPlace(place, prompter, { 'cache-gb': 0.25, 'min-free-gb': 7, 'discard-days': 2, 'escalated-days': 30, 'frigate-host': 'other', 'frigate-container': 'nvr', 'frigate-url': 'http://127.0.0.1:5001', root: '' }, true);
    expect(lines[0]).toMatch(/saved .*media-store\.json/);
    const again = loadPlace(file, { baseDir: base });
    expect(again.retention).toEqual({ discarded_days: 2, escalated_days: 30, min_free_gb: 7 });
    expect(again.store.config.buckets.clips).toEqual({ kind: 'cache', capBytes: Math.round(0.25 * 1024 ** 3) });
    expect(again.store.config.buckets.inbox).toEqual({ kind: 'data', retainDays: 30 });
    expect(again.frigate.url).toBe('http://127.0.0.1:5001');
    expect(viaParts(again.frigate.via)).toEqual({ host: 'other', container: 'nvr' });
  });
  it('reads the host and container back out of a via command', () => {
    expect(viaParts(sshVia('beelink', 'frigate'))).toEqual({ host: 'beelink', container: 'frigate' });
    expect(sshVia('', 'frigate')).toEqual([]);
  });
});

describe('triggers and routes', () => {
  const triggers = [
    { name: 'frigate-events', kind: 'poll' as const, source: 'frigate' },
    { name: 'digest', kind: 'schedule' as const, every_s: 3600, ticket_kind: 'digest' },
    { name: 'off', kind: 'poll' as const, source: 'x', enabled: false }
  ];
  it('polls every run and schedules by interval', () => {
    expect(dueTriggers(triggers, { lastRun: { digest: 1000 } }, 2000).map(t => t.name)).toEqual(['frigate-events']);
    expect(dueTriggers(triggers, { lastRun: { digest: 1000 } }, 4600).map(t => t.name)).toEqual(['frigate-events', 'digest']);
    expect(dueTriggers(triggers, { lastRun: {} }, 10).map(t => t.name)).toEqual(['frigate-events', 'digest']);
  });
  it('routes a ticket kind to the triage rules or a named graph, and says when nothing does', () => {
    const place = { routes: { security: { triage: true }, digest: { graph: 'daily-digest' } } };
    expect(routeOf(place, 'security')).toEqual({ triage: true });
    expect(routeOf(place, 'digest')).toEqual({ triage: false, graph: 'daily-digest' });
    expect(routeOf(place, 'upload')).toBeUndefined();
  });
});
