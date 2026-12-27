// Builds the prototypes into one page that opens with a double click: node prototypes/build.mjs <folder>
import { svelte } from '@sveltejs/vite-plugin-svelte'
import { writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { build } from 'vite'
const out = process.argv[2]
await build({
  configFile: false, root: fileURLToPath(new URL('..', import.meta.url)), plugins: [svelte()], logLevel: 'warn', publicDir: false,
  define: { 'process.env.NODE_ENV': '"production"' },
  build: { outDir: out, emptyOutDir: false, assetsInlineLimit: 1e8, cssCodeSplit: false, lib: { entry: 'prototypes/main.ts', formats: ['iife'], name: 'Proto', fileName: () => 'app.js', cssFileName: 'app' } },
})
writeFileSync(join(out, 'index.html'), '<!doctype html><html lang="en" data-theme="dark"><meta charset="utf-8"><title>Cratewise prototypes</title><link rel="stylesheet" href="app.css"><body><div id="app"></div><script src="data.js"></script><script src="app.js"></script></body></html>\n')
