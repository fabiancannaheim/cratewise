// Which sections are folded shut, and small per-page choices such as the order of the
// playlists. Kept on this computer, so a page looks the way it was left.

const KEY = 'cratewise.folds'

function read(): Record<string, boolean | string> {
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? '{}') ?? {}
  } catch {
    return {}
  }
}

const kept = $state(read())

export function remembered<T extends boolean | string>(id: string, start: T): T {
  const v = kept[id]
  return typeof v === typeof start ? (v as T) : start
}

export function remember(id: string, value: boolean | string): void {
  kept[id] = value
  localStorage.setItem(KEY, JSON.stringify(kept))
}
