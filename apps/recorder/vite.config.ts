import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { type Plugin, defineConfig } from 'vite';

// The page is built into the engine, which serves it: `media record LIBRARY`.
// While working on it, `media record LIBRARY --no-open` serves the API and `pnpm dev` the page,
// which hands every /api/ request on to it.
const ENGINE = process.env.MEDIA_RECORD_URL ?? 'http://127.0.0.1:8860';

// While the page is worked on, only the page itself may reach the engine through this server:
// a request to /api/ from any other page, or by any other host name, is turned away here.
function ownPageOnly(): Plugin {
  return {
    name: 'own-page-only',
    apply: 'serve',
    configureServer(server) {
      server.middlewares.use((request, response, next) => {
        if (!request.url?.startsWith('/api/')) return next();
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

export default defineConfig({
  base: './',
  plugins: [ownPageOnly(), react(), tailwindcss()],
  build: {
    outDir: '../../python/constructive_media/record/page',
    emptyOutDir: true,
    chunkSizeWarningLimit: 2000,
  },
  server: {
    host: '127.0.0.1',
    proxy: {
      '/api': {
        target: ENGINE,
        changeOrigin: true,
        // The engine answers only its own page. The page's origin was checked above; it is handed on as the
        // engine's own, which is what this page stands in for, so a request from a page still says it came from one.
        configure: (proxy) =>
          proxy.on('proxyReq', (request) => {
            if (request.getHeader('origin')) request.setHeader('origin', new URL(ENGINE).origin);
          }),
      },
    },
  },
});
