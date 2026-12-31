// App-wide UI state: overlays (command palette, shortcut sheet), theme, density, the open deck.

import { asking } from './ask.svelte'

// The saved theme comes first: charts drawn on a canvas read `ui.light` while they start.
const saved = localStorage.getItem('cratewise.theme')
if (saved) document.documentElement.dataset.theme = saved

/** How much fits on the screen: text, rows and buttons follow (sizes in app.css). */
export const DENSITIES = ['comfortable', 'cozy', 'compact'] as const
export type Density = (typeof DENSITIES)[number]
/** Height of a library row in px, the same as --row. */
export const ROW: Record<Density, number> = { comfortable: 52, cozy: 42, compact: 32 }
const wanted = localStorage.getItem('cratewise.density') as Density
const density = DENSITIES.includes(wanted) ? wanted : 'comfortable'
document.documentElement.dataset.density = density

export const ui = $state({
  density: density as Density,
  palette: false,
  shortcuts: false,
  light: document.documentElement.dataset.theme === 'light',
  /** Track a page shows large, with its waveform: if that is what plays, the player bar steps aside. */
  deck: null as number | null,
})

export function toggleTheme(): void {
  ui.light = !ui.light
  const next = ui.light ? 'light' : 'dark'
  document.documentElement.dataset.theme = next
  localStorage.setItem('cratewise.theme', next)
}

export function setDensity(d: Density): void {
  ui.density = d
  document.documentElement.dataset.density = d
  localStorage.setItem('cratewise.density', d)
}

/** True when the key press belongs to a text field (don't treat it as a shortcut). */
export function typing(e: KeyboardEvent): boolean {
  return !!(e.target as HTMLElement | null)?.closest?.('input, select, textarea, [contenteditable]')
}

/** An overlay (palette, shortcut sheet, quarantine dialog) has the keyboard. */
export function overlayOpen(): boolean {
  return ui.palette || ui.shortcuts || asking.q !== null
}
