import { svelte } from '@sveltejs/vite-plugin-svelte'
import { defineConfig } from 'vite'

// The page with the landscape that others get: one script with the style and the font in
// it, nothing beside it. core/picture.py puts it into the page. Runs after the app's own build.
export default defineConfig({
  plugins: [svelte()],
  publicDir: false,
  build: {
    outDir: '../src/cratewise/static/share',
    emptyOutDir: true,
    assetsInlineLimit: 1_000_000,
    rollupOptions: {
      input: 'src/share/main.ts',
      output: { format: 'iife', entryFileNames: 'viewer.js' },
    },
  },
})
