import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { VitePWA } from 'vite-plugin-pwa';

const headers = {
  'Cross-Origin-Opener-Policy': 'same-origin',
  'Cross-Origin-Embedder-Policy': 'require-corp',
};

// Dev: Vite proxies API/WebSocket to the local backend (port 8765), so the
// frontend is same-origin in dev too. Production build can be served by
// FastAPI under /app (build with VITE_BASE=/app/ npm run build).
const proxy = {
  '/api': 'http://127.0.0.1:8765',
  '/ws': { target: 'ws://127.0.0.1:8765', ws: true },
};

export default defineConfig({
  base: process.env.VITE_BASE || '/',
  plugins: [
    react(),
    VitePWA({
      registerType: 'autoUpdate',
      workbox: { globPatterns: ['**/*.{js,css,html,woff2,svg}'] },
      manifest: {
        name: 'Readaloud',
        short_name: 'Readaloud',
        display: 'standalone',
        background_color: '#EFE6D2',
        theme_color: '#111111',
        icons: [{ src: 'icon.svg', sizes: 'any', type: 'image/svg+xml' }],
      },
    }),
  ],
  server: { headers, proxy },
  preview: { headers, proxy },
});
