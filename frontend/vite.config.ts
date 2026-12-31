import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [react()],
  base: './', // the Android app loads the page from its own files
  worker: { format: 'es' },
  // three.js is about 600 kB and loads after the chat.
  build: { chunkSizeWarningLimit: 800 },
  // The character lives in ../avatar.
  server: { fs: { allow: ['..'] }, proxy: { '/ws': { target: 'ws://127.0.0.1:8780', ws: true }, '/skills': { target: 'ws://127.0.0.1:8780', ws: true } } },
});
