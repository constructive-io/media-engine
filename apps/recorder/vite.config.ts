import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// The page is built into the engine, which serves it: `media record LIBRARY`.
// While working on it, `media record LIBRARY --no-open` serves the API and `pnpm dev` the page,
// which hands every /api/ request on to it.
const ENGINE = process.env.MEDIA_RECORD_URL ?? 'http://127.0.0.1:8860';

export default defineConfig({
  base: './',
  plugins: [react(), tailwindcss()],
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
        // The engine answers only its own page; this proxy speaks for it while the page is worked on.
        configure: (proxy) => proxy.on('proxyReq', (request) => request.removeHeader('origin')),
      },
    },
  },
});
