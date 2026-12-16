import { resolve } from 'node:path';

import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { type Plugin, defineConfig } from 'vite';

// One app for the pages the engine serves. Each page is a folder of `src/` with an `index.html` and a
// `main.tsx`, built on its own into the Python package, beside the server that serves it:
//
//   vite build --mode cut     ->  python/constructive_media/shorts/cutpage/   (`media shorts edit`)
//   vite build --mode view    ->  python/constructive_media/notes/viewpage/   (`media view`)
//
// What the pages share is in `src/shared/`. A new page is a new entry here and a new `vite build --mode`
// in package.json's `build`.
const PAGES: Record<string, { out: string; engine: string }> = {
  cut: { out: '../../python/constructive_media/shorts/cutpage', engine: 'http://127.0.0.1:8794' },
  view: { out: '../../python/constructive_media/notes/viewpage', engine: 'http://127.0.0.1:8791' },
};

// While a page is worked on (`pnpm dev`), the engine serves the API (`media shorts edit SHORT.conv --no-open`)
// and this server the page. The engine gives its page a token in the page itself; here it is read from the
// engine's own page and written into this one, so the page asks as the engine's would. Start the engine first:
// a page loaded before it was up has no token, and is refused every change until it is loaded again.
function engineToken(engine: string): Plugin {
  return {
    name: 'engine-token',
    apply: 'serve',
    async transformIndexHtml(html) {
      try {
        const served = await (await fetch(engine)).text();
        const token = /<meta name="media-token" content="([^"]*)"/.exec(served)?.[1];
        return token ? html.replace('{{token}}', token) : html;
      } catch {
        return html;
      }
    },
  };
}

// Only the page itself may reach the engine through this server: a request to it from any other page, or
// by any other host name, is turned away here.
function ownPageOnly(paths: string[]): Plugin {
  return {
    name: 'own-page-only',
    apply: 'serve',
    configureServer(server) {
      server.middlewares.use((request, response, next) => {
        if (!paths.some((path) => request.url?.startsWith(path))) return next();
        const port = request.socket.localPort;
        const here = [`127.0.0.1:${port}`, `localhost:${port}`];
        const origin = request.headers.origin;
        if (here.includes(request.headers.host ?? '') && (origin === undefined || here.some((one) => origin === `http://${one}`))) return next();
        response.statusCode = 403;
        response.setHeader('content-type', 'application/json');
        response.end(JSON.stringify({ error: 'this serves the machine it runs on, and only its own page' }));
      });
    },
  };
}

const HANDED_ON = ['/api', '/media', '/rendered', '/thumb', '/preview'];

export default defineConfig(({ mode }) => {
  const page = PAGES[mode];
  if (!page) throw new Error(`no page called ${mode}: one of ${Object.keys(PAGES).join(', ')} (vite build --mode NAME)`);
  const engine = process.env.MEDIA_PAGE_URL ?? page.engine;
  return {
    root: resolve(__dirname, 'src', mode),
    base: './',
    plugins: [ownPageOnly(HANDED_ON), engineToken(engine), react(), tailwindcss()],
    build: {
      outDir: resolve(__dirname, page.out),
      emptyOutDir: true,
      chunkSizeWarningLimit: 2000,
    },
    server: {
      host: '127.0.0.1',
      // The engine answers a browser that asks for it by its own name.
      proxy: Object.fromEntries(HANDED_ON.map((path) => [path, { target: engine, changeOrigin: true }])),
    },
  };
});
