// App-wide UI state: overlays (command palette, shortcut sheet), theme, the open deck.

import { asking } from './ask.svelte'

// The saved theme comes first: charts drawn on a canvas read `ui.light` while they start.
const saved = localStorage.getItem('cratewise.theme')
if (saved) document.documentElement.dataset.theme = saved

export const ui = $state({
  palette: false,
  shortcuts: false,
  light: document.documentElement.dataset.theme === 'light',
  /** Track shown in the Library's deck: if that is what plays, the player bar steps aside. */
  deck: null as number | null,
})

export function toggleTheme(): void {
  ui.light = !ui.light
  const next = ui.light ? 'light' : 'dark'
  document.documentElement.dataset.theme = next
  localStorage.setItem('cratewise.theme', next)
}

/** True when the key press belongs to a text field (don't treat it as a shortcut). */
export function typing(e: KeyboardEvent): boolean {
  return !!(e.target as HTMLElement | null)?.closest?.('input, select, textarea, [contenteditable]')
}

/** An overlay (palette, shortcut sheet, quarantine dialog) has the keyboard. */
export function overlayOpen(): boolean {
  return ui.palette || ui.shortcuts || asking.q !== null
}
