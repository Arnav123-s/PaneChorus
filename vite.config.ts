import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    // The desktop service. Start it with: python -m panechorus --dev --no-window
    proxy: { '/api': { target: 'http://127.0.0.1:4782', changeOrigin: true, ws: true } },
  },
});
