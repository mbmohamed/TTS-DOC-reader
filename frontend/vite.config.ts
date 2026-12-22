import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { VitePWA } from 'vite-plugin-pwa';
const headers = { 'Cross-Origin-Opener-Policy': 'same-origin', 'Cross-Origin-Embedder-Policy': 'require-corp' };
export default defineConfig({ plugins: [react(), VitePWA({ registerType: 'autoUpdate', workbox: { globPatterns: ['**/*.{js,css,html,woff2,svg}'] }, manifest: { name: 'Readaloud', short_name: 'Readaloud', display: 'standalone', background_color: '#EFE6D2', theme_color: '#111111', icons: [{ src: 'icon.svg', sizes: 'any', type: 'image/svg+xml' }] } })], server: { headers }, preview: { headers } });
