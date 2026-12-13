import { mkdtempSync, rmSync, utimesSync, writeFileSync, existsSync, readFileSync } from 'fs';
import { tmpdir } from 'os';
import { join } from 'path';

import { flatKey, MediaStore, objectPath, registerIngester, getIngester, runStoreCommand, applyStoreAnswers, loadConfig } from '../src';

const sleep = (ms: number) => new Promise(r => setTimeout(r, ms));
let base: string;
let n = 0;
const open = () => MediaStore.open(`store-test-${process.pid}-${n++}`, { baseDir: base });

beforeEach(() => { base = mkdtempSync(join(tmpdir(), 'media-store-')); });
afterEach(() => { rmSync(base, { recursive: true, force: true }); });

describe('layout', () => {
  it('flattens keys the way the Python side does', () => {
    expect(flatKey('clips/a b/ü.mp4')).toBe('clips%2Fa%20b%2F%C3%BC.mp4');
    expect(flatKey('plain-1_2.jpg')).toBe('plain-1_2.jpg');
  });
  it('puts cache buckets flat under the cache folder and data buckets under data/buckets', () => {
    const s = open();
    expect(objectPath(s.config, 'clips', 'x/y.mp4')).toBe(join(s.config.dirs.cache, 'clips', 'x%2Fy.mp4'));
    expect(objectPath(s.config, 'inbox', 'items/k/a.jpg')).toBe(join(s.config.dirs.data, 'buckets', 'inbox', 'items/k/a.jpg'));
  });
  it('refuses keys that leave the bucket', async () => {
    const s = open();
    await expect(s.bucket('inbox').put('../x', Buffer.from('x'))).rejects.toThrow(/relative/);
  });
});

describe('config', () => {
  it('saves under appstash config and reloads over defaults, with the folders it resolved', () => {
    const s = open();
    s.config.minFreeGb = 9;
    s.setBucket('thumbs', { kind: 'cache', capBytes: 5 });
    const file = s.save();
    expect(file).toBe(join(s.config.dirs.config, 'media-store.json'));
    const saved = JSON.parse(readFileSync(file, 'utf8'));
    expect(saved.dirs.cache).toBe(s.config.dirs.cache);
    const again = loadConfig(s.config.app, { baseDir: base });
    expect(again.minFreeGb).toBe(9);
    expect(again.buckets.thumbs).toEqual({ kind: 'cache', capBytes: 5 });
  });
  it('shows a bucket added to the defaults after the config was saved', () => {
    const s = open();
    s.save();
    const again = loadConfig(s.config.app, { baseDir: base, defaults: { buckets: { ...s.config.buckets, review: { kind: 'data', retainDays: 30 } } } });
    expect(again.buckets.review).toEqual({ kind: 'data', retainDays: 30 });
    expect(again.buckets.inbox).toEqual({ kind: 'data', retainDays: 14 });
  });
  it('rejects a bad bucket', () => {
    const s = open();
    expect(() => s.setBucket('Bad Name', { kind: 'data' })).toThrow(/bucket name/);
    s.config.buckets.c = { kind: 'cache', capBytes: 0 };
    expect(() => s.save()).toThrow(/capBytes/);
  });
  it('applies setup answers: root override, cache cap and free floor', () => {
    const s = open();
    applyStoreAnswers(s, { root: join(base, 'elsewhere'), 'cache-gb': 0.5, 'min-free-gb': 3 });
    expect(s.config.root).toBe(join(base, 'elsewhere'));
    expect(s.config.buckets.clips).toEqual({ kind: 'cache', capBytes: Math.round(0.5 * 1024 ** 3) });
    expect(s.config.minFreeGb).toBe(3);
    expect(objectPath(s.config, 'inbox', 'a.jpg')).toBe(join(base, 'elsewhere', 'inbox', 'a.jpg'));
    applyStoreAnswers(s, { root: '' });
    expect(s.config.root).toBeUndefined();
  });
});

describe('objects', () => {
  it('puts, reads back, lists and removes in a data bucket and a cache bucket', async () => {
    const s = open();
    const inbox = s.bucket('inbox');
    const o = await inbox.put('items/k/a.jpg', Buffer.from('abc'));
    expect(o).toMatchObject({ bucket: 'inbox', key: 'items/k/a.jpg', size: 3, contentType: 'image/jpeg' });
    expect(o.sha256).toMatch(/^[0-9a-f]{64}$/);
    expect(readFileSync(await inbox.localPath('items/k/a.jpg'), 'utf8')).toBe('abc');
    expect((await inbox.list('items/')).map(x => x.key)).toEqual(['items/k/a.jpg']);
    expect(await inbox.ref('items/k/a.jpg')).toBe('store://inbox/items/k/a.jpg');
    const clips = s.bucket('clips');
    await clips.put('clips/k/c.mp4', Buffer.from('vid'));
    expect((await clips.list()).map(x => x.key)).toEqual(['clips/k/c.mp4']);
    await clips.remove('clips/k/c.mp4');
    expect(await clips.exists('clips/k/c.mp4')).toBe(false);
  });
  it('moves a file in', async () => {
    const s = open();
    const src = join(base, 'x.jpg');
    writeFileSync(src, 'xyz');
    await s.bucket('inbox').put('x.jpg', { file: src, move: true });
    expect(existsSync(src)).toBe(false);
    expect(readFileSync(await s.bucket('inbox').localPath('x.jpg'), 'utf8')).toBe('xyz');
  });
});

describe('policies', () => {
  it('trims a cache by size, least lately used first, and a read counts as a use', async () => {
    const s = open();
    s.setBucket('clips', { kind: 'cache', capBytes: 700 });
    const c = s.bucket('clips');
    // Gaps are wide because the OS may read a new file (and so move its access time) a little after it is made.
    for (const k of ['a', 'b', 'c']) await c.put(k, Buffer.alloc(300, k));
    await sleep(400);
    // Every read is a use: b, then c, then a, so b is the least lately used.
    for (const k of ['b', 'c', 'a']) { await c.localPath(k); await sleep(60); }
    const later = Date.now() + 3_600_000;
    const dry = await s.prune({ bucket: 'clips', dryRun: true, now: later, recentMs: 0 });
    expect(dry[0]).toMatchObject({ removed: 1, bytes: 300, dryRun: true });
    expect(await c.exists('b')).toBe(true);
    await s.prune({ bucket: 'clips', now: later, recentMs: 0 });
    expect(await c.exists('b')).toBe(false);
    expect(await c.exists('a')).toBe(true);
    expect(await c.exists('c')).toBe(true);
  });
  it('leaves what was used in the last ten minutes alone', async () => {
    const s = open();
    s.setBucket('clips', { kind: 'cache', capBytes: 10 });
    await s.bucket('clips').put('a', Buffer.alloc(300));
    await s.prune({ bucket: 'clips' });
    expect(await s.bucket('clips').exists('a')).toBe(true);
  });
  it('removes data older than its days and keeps the rest; a kept bucket loses nothing', async () => {
    const s = open();
    const inbox = s.bucket('inbox');
    await inbox.put('old.jpg', Buffer.from('1'));
    await inbox.put('new.jpg', Buffer.from('2'));
    const old = new Date(Date.now() - 20 * 86_400_000);
    utimesSync(await inbox.localPath('old.jpg'), old, old);
    await s.bucket('incidents').put('pkg/summary.md', Buffer.from('s'));
    utimesSync(await s.bucket('incidents').localPath('pkg/summary.md'), old, old);
    const res = await s.prune();
    expect(res.find(r => r.bucket === 'inbox')).toMatchObject({ removed: 1 });
    expect(res.find(r => r.bucket === 'incidents')).toMatchObject({ removed: 0, why: 'kept' });
    expect(await inbox.exists('old.jpg')).toBe(false);
    expect(await inbox.exists('new.jpg')).toBe(true);
    expect(await s.bucket('incidents').exists('pkg/summary.md')).toBe(true);
  });
  it('clears caches and never data', async () => {
    const s = open();
    await s.bucket('clips').put('a', Buffer.alloc(100));
    await s.bucket('inbox').put('a', Buffer.alloc(100));
    expect(await s.clearCache()).toBe(100);
    expect(await s.bucket('clips').exists('a')).toBe(false);
    expect(await s.bucket('inbox').exists('a')).toBe(true);
    await expect(s.clearCache('inbox')).rejects.toThrow(/data bucket/);
  });
});

describe('commands and ingesters', () => {
  it('prints info per bucket', async () => {
    const s = open();
    await s.bucket('inbox').put('a.jpg', Buffer.alloc(2048));
    const lines = await runStoreCommand(s, 'info', {});
    expect(lines.join('\n')).toMatch(/inbox\s+data, 14 days\s+1 objects/);
    expect(lines.join('\n')).toMatch(/clips\s+cache, cap 1.0 GB/);
  });
  it('looks an ingester up by type', () => {
    registerIngester({ type: 'test-source', ingest: async () => ({ tickets: 0, later: 0, failed: [] }) });
    expect(getIngester('test-source').type).toBe('test-source');
    expect(() => getIngester('nope')).toThrow(/no ingester/);
  });
});
