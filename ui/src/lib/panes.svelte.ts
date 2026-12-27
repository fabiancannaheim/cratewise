// How wide the user dragged the movable parts of a page. Empty: the design's own width.

const KEY = 'cratewise.panes'

function load(): Record<string, number> {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(KEY) ?? '{}')
    if (typeof saved !== 'object' || saved === null) return {}
    return Object.fromEntries(Object.entries(saved).filter((e): e is [string, number] => Number.isFinite(e[1])))
  } catch {
    return {}
  }
}

export const panes = $state<Record<string, number>>(load())

export function setPane(name: string, px: number | null): void {
  if (px === null) delete panes[name]
  else panes[name] = Math.round(px)
}

export function keepPanes(): void {
  localStorage.setItem(KEY, JSON.stringify(panes))
}

/** A width for `grid-template-columns`: what the user chose, but the rest keeps `rest` px. */
export function paneWidth(name: string, normal: string, min: number, rest: number): string {
  const px = panes[name]
  return px === undefined ? normal : `clamp(${min}px, ${px}px, max(${min}px, calc(100% - ${rest}px)))`
}
