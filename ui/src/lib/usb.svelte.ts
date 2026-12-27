/** Export to a USB stick for Pioneer players (M18): what is ticked on its page. */
import { navigate } from './router.svelte'

export interface Stick {
  path: string
  id: string
  name: string
  file_system: string
  free_bytes: number
  total_bytes: number
  made_by: 'cratewise' | 'rekordbox' | null
  playlists: string[]
  problem: string | null
}

export interface UsbPreview {
  tracks: number
  missing: number
  swapped: string[]
  unplayable: string[]
  without_bpm: string[]
  changes: { copy_bytes: number; copy_tracks: number; remove_tracks: number; fits: boolean } | null
}

export interface UsbResult {
  stick: string
  playlists: number
  tracks: number
  copied: number
  already_there: number
  removed: number
  grids_rekordbox: number
  grids_own: number
  without_grid: string[]
  unplayable: string[]
  too_big: string[]
  swapped: string[]
  failed: number
  missing: number
}

const TAGS_KEY = 'cratewise.usb.tags'

export const usb = $state({ picked: [] as number[], tags: localStorage.getItem(TAGS_KEY) === '1' })

export function setTags(on: boolean): void {
  usb.tags = on
  localStorage.setItem(TAGS_KEY, on ? '1' : '0')
}

/** Open the USB page, with these playlists ticked as well. */
export function exportToUsb(playlists: number[] = []): void {
  usb.picked = [...new Set([...usb.picked, ...playlists])]
  navigate('usb')
}

export function usbSummary(r: UsbResult): string {
  const lists = `${r.playlists} playlist${r.playlists === 1 ? '' : 's'}`
  const grids = r.without_grid.length ? ` (${r.without_grid.length} without beat grid)` : ''
  return `${lists}, ${r.tracks.toLocaleString()} track${r.tracks === 1 ? '' : 's'}${grids}`
}
