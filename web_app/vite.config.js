import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Conservative build for Telegram WebView (older Chromium).
// Avoid experimental targets, legacy polyfills and aggressive compression.
export default defineConfig({
  plugins: [react()],
  build: {
    // Telegram Desktop / older mobile WebViews: stay below modern-only syntax.
    target: ['es2019', 'chrome90'],
    cssTarget: 'chrome90',
    minify: 'esbuild',
    cssMinify: true,
    sourcemap: false,
    modulePreload: {
      polyfill: false,
    },
    reportCompressedSize: false,
    chunkSizeWarningLimit: 2000,
    rollupOptions: {
      output: {
        // Keep chunks simple — no experimental manual splitting.
        inlineDynamicImports: false,
      },
    },
  },
  esbuild: {
    target: 'es2019',
    legalComments: 'none',
  },
  optimizeDeps: {
    esbuildOptions: {
      target: 'es2019',
    },
  },
  server: {
    host: true,
    allowedHosts: true,
    headers: {
      // Safer defaults for iframe / WebView embedding.
      'X-Content-Type-Options': 'nosniff',
      'Referrer-Policy': 'no-referrer',
    },
    proxy: {
      '/api': {
        target: process.env.VITE_API_PROXY_TARGET || 'http://127.0.0.1:8000',
        changeOrigin: true,
        // Пробрасываем auth-заголовки Telegram без потерь.
        configure: (proxy) => {
          proxy.on('proxyReq', (proxyReq, req) => {
            const initData = req.headers['x-telegram-init-data']
              || req.headers['x-telegram-initdata'];
            const auth = req.headers.authorization;
            const tgUserId = req.headers['x-telegram-user-id']
              || req.headers['x-telegram-id'];
            if (initData) {
              proxyReq.setHeader('X-Telegram-Init-Data', initData);
              proxyReq.setHeader('X-Telegram-InitData', initData);
            }
            if (auth) {
              proxyReq.setHeader('Authorization', auth);
            }
            if (tgUserId) {
              proxyReq.setHeader('X-Telegram-User-Id', tgUserId);
            }
          });
        },
      },
      '/media': {
        target: process.env.VITE_API_PROXY_TARGET || 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
      '/fipi_media': {
        target: process.env.VITE_API_PROXY_TARGET || 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
  preview: {
    headers: {
      'X-Content-Type-Options': 'nosniff',
      'Referrer-Policy': 'no-referrer',
    },
  },
})
