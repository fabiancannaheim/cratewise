// App-wide UI state: overlays (command palette, shortcut sheet), theme, sidebar.

export const ui = $state({
  palette: false,
  shortcuts: false,
  light: document.documentElement.dataset.theme === 'light',
  collapsed: localStorage.getItem('cratewise.sidebar') === 'collapsed',
})

export function toggleTheme(): void {
  ui.light = !ui.light
  const next = ui.light ? 'light' : 'dark'
  document.documentElement.dataset.theme = next
  localStorage.setItem('cratewise.theme', next)
}

export function toggleSidebar(): void {
  ui.collapsed = !ui.collapsed
  localStorage.setItem('cratewise.sidebar', ui.collapsed ? 'collapsed' : 'open')
}

/** True when the key press belongs to a text field (don't treat it as a shortcut). */
export function typing(e: KeyboardEvent): boolean {
  return !!(e.target as HTMLElement | null)?.closest?.('input, select, textarea, [contenteditable]')
}

/** An overlay (palette, shortcut sheet, quarantine dialog) has the keyboard. */
export function overlayOpen(): boolean {
  return ui.palette || ui.shortcuts
}
