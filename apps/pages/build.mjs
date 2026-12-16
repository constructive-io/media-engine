// Builds every page that has been written: each folder of `src/` named in pages.json that holds an
// `index.html`. A page named there and not yet written is passed over, so the table can run ahead of the pages.
import { spawnSync } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const pages = JSON.parse(readFileSync(resolve(here, 'pages.json'), 'utf8'));
const asked = process.argv.slice(2);
for (const name of asked) {
  if (!(name in pages)) {
    console.error(`no page called ${name}: one of ${Object.keys(pages).join(', ')}`);
    process.exit(2);
  }
}
for (const name of asked.length ? asked : Object.keys(pages)) {
  if (!existsSync(resolve(here, 'src', name, 'index.html'))) {
    if (asked.length) {
      console.error(`${name} is not written yet: no src/${name}/index.html`);
      process.exit(2);
    }
    continue;
  }
  const built = spawnSync('vite', ['build', '--mode', name], { cwd: here, stdio: 'inherit', shell: process.platform === 'win32' });
  if (built.status !== 0) process.exit(built.status ?? 1);
}
