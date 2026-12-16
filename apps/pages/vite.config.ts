import type { IncomingMessage } from 'node:http';
import { resolve } from 'node:path';

import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { type HttpProxy, type Plugin, defineConfig } from 'vite';

type ProxyServer = HttpProxy.Server;

import pages from './pages.json';

// One app for the pages the engine serves. Each page is a folder of `src/` with an `index.html` and a
// `main.tsx`, built on its own into the Python package, beside the server that serves it. `pages.json` names
// them: where each is built to, and where the engine serves it while the page is worked on.
//
//   pnpm build                   every page that is written
//   pnpm build:page view         one of them
//   pnpm dev:page view           one of them, served here, with the engine behind it
//
// What the pages share is in `src/shared/`. A new page is a new folder of `src/` and a line of `pages.json`.
const PAGES: Record<string, { out: string; engine: string; serves: string }> = pages;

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

/** Whether a request was made of this server by its own page, or by no page at all. */
function own(request: IncomingMessage): boolean {
  const port = request.socket.localPort;
  const here = [`127.0.0.1:${port}`, `localhost:${port}`];
  const origin = request.headers.origin;
  return here.includes(request.headers.host ?? '') && (origin === undefined || here.some((one) => origin === `http://${one}`));
}

// Only the page itself may reach the engine through this server: a request to it from any other page, or
// by any other host name, is turned away here.
function ownPageOnly(paths: string[]): Plugin {
  return {
    name: 'own-page-only',
    apply: 'serve',
    configureServer(server) {
      server.middlewares.use((request, response, next) => {
        if (!paths.some((path) => request.url?.startsWith(path)) || own(request)) return next();
        response.statusCode = 403;
        response.setHeader('content-type', 'application/json');
        response.end(JSON.stringify({ error: 'this serves the machine it runs on, and only its own page' }));
      });
    },
  };
}

const HANDED_ON = ['/api', '/media', '/rendered', '/thumb', '/preview'];
// A conversation is a WebSocket (`media talk`). The engine opens one only for its own page, so this page's is
// handed on as the engine's own, and anything else's as whatever it is, for the engine to turn away.
const SOCKETS = ['/talk'];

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
      proxy: {
        ...Object.fromEntries(HANDED_ON.map((path) => [path, { target: engine, changeOrigin: true }])),
        ...Object.fromEntries(
          SOCKETS.map((path) => [
            path,
            { target: engine, changeOrigin: true, ws: true, configure: (proxy: ProxyServer) => void proxy.on('proxyReqWs', (asking, request) => void (own(request) && asking.setHeader('origin', engine))) },
          ]),
        ),
      },
    },
  };
});
