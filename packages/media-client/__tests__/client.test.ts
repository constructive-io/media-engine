import { chmodSync, mkdtempSync, rmSync, writeFileSync } from 'fs';
import { tmpdir } from 'os';
import { join } from 'path';

import { MediaClient, MediaError } from '../src';

let dir: string;
let fake: string;
beforeAll(() => {
  dir = mkdtempSync(join(tmpdir(), 'media-client-'));
  fake = join(dir, 'media');
  // A stand-in for the engine: prints what it was asked, so the tests see the exact command line.
  writeFileSync(fake, `#!/usr/bin/env node
const args = process.argv.slice(2);
let input = '';
process.stdin.on('data', d => (input += d));
process.stdin.on('end', () => {
  const b = args[1];
  if (b === 'probe') { console.log('noise'); console.log(JSON.stringify({ stills: JSON.parse(input).map(s => ({ key: s.key, people: [], faces: [] })), notes: [], failed: [] })); }
  else if (b === 'index') console.log('3 stills from 2 events and 1 stretches');
  else if (b === 'add') console.log('12 stills from clip.mp4');
  else if (b === 'look') { console.log('looking'); console.log('5 stills: 2 people'); }
  else if (b === 'trace') console.log(JSON.stringify([{ camera: 'lobby', from: 'a', to: 'b' }]));
  else if (b === 'bad') { console.error('first\\nsecond\\nboom'); process.exit(3); }
  else if (b === 'slow') setInterval(() => {}, 1000);
  else console.log(JSON.stringify(args));
});
`);
  chmodSync(fake, 0o755);
});
afterAll(() => rmSync(dir, { recursive: true, force: true }));

const client = () => new MediaClient({ command: [fake], name: 'test' });

it('probes stills through stdin and parses the last JSON line', async () => {
  const r = await client().probe([{ key: 'k', path: 'store://inbox/a.jpg', camera: 'lobby', at: 1 }]);
  expect(r.value.stills).toEqual([{ key: 'k', people: [], faces: [] }]);
  expect(r.seconds).toBeGreaterThanOrEqual(0);
});
it('builds index, add, look and trace command lines and reads their output', async () => {
  const c = client();
  expect((await c.index({ cameras: ['a', 'b'], since: 0, until: 60, into: 'store://frames', every: 3, most: 8 })).value.stills).toBe(3);
  expect((await c.add({ clip: 'store://clips/x', camera: 'a', start: 0, into: 'store://frames', fps: 2 })).value.stills).toBe(12);
  expect((await c.look({ cameras: ['a'], since: 0, until: 5, plates: false })).value.summary).toBe('5 stills: 2 people');
  expect((await c.trace({ track: 7, topology: 't.json', within: 30 })).value).toEqual([{ camera: 'lobby', from: 'a', to: 'b' }]);
});
it('passes arguments exactly', async () => {
  const ran = await client().run(['watch', 'x', '--into', 'store://frames']);
  expect(JSON.parse(ran.stdout)).toEqual(['watch', 'x', '--into', 'store://frames']);
});
it('sets the device for look in the environment', async () => {
  const c = new MediaClient({ command: ['sh', '-c', 'echo "$CONSTRUCTIVE_MEDIA_DEVICE"; cat >/dev/null', 'x'] });
  expect((await c.look({ device: 'mps' })).value.summary).toBe('mps');
});
it('turns a bad exit into one error with the tail of stderr', async () => {
  const error: MediaError = await client().run(['watch', 'bad']).catch(e => e);
  expect(error).toBeInstanceOf(MediaError);
  expect(error.code).toBe(3);
  expect(error.message).toMatch(/failed \(3\): first \| second \| boom \[on test\]/);
});
it('times out and kills a command that does not finish', async () => {
  const error: MediaError = await client().run(['watch', 'slow'], { timeoutMs: 200 }).catch(e => e);
  expect(error).toBeInstanceOf(MediaError);
  expect(error.timedOut).toBe(true);
});
it('says so when the engine prints something that is not JSON', async () => {
  const c = new MediaClient({ command: ['sh', '-c', 'cat >/dev/null; echo not json', 'x'] });
  await expect(c.probe([])).rejects.toThrow(/not JSON/);
});
it('says so when the command cannot start', async () => {
  await expect(new MediaClient({ command: ['/no/such/media'] }).run(['watch'])).rejects.toThrow(/could not start/);
});
it('goes through a prefix to run elsewhere, carrying the environment', async () => {
  const c = new MediaClient({ command: ['sh', '-c', 'echo "$CONSTRUCTIVE_MEDIA_DEVICE"', 'x'], via: ['env', 'A=1'] });
  const ran = await c.run(['watch'], { env: { CONSTRUCTIVE_MEDIA_DEVICE: 'cpu' } });
  expect(ran.stdout.trim()).toBe('cpu');
});
