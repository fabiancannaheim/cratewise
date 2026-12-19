import { svelte } from '@sveltejs/vite-plugin-svelte'
import { defineConfig } from 'vite'

// The production build goes straight into the Python package, which serves it.
// In development, `npm run dev` serves the UI on :5173 and forwards /api to the
// Python server started with `uv run cratewise serve --no-open`.
export default defineConfig({
  plugins: [svelte()],
  build: {
    outDir: '../src/cratewise/static',
    emptyOutDir: true,
  },
  server: {
    proxy: {
      '/api': 'http://127.0.0.1:8765',
    },
  },
})
