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

/** Songs the club check found something in: export them, or leave those out? */
export type LeaveOut = 'none' | 'problems' | 'all'

export interface UsbPreview {
  tracks: number
  left_out: string[]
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
  with_cues: number
  /** Lists of played songs read from the stick and kept. */
  history: number
  grids_rekordbox: number
  grids_own: number
  /** Not in reports from before M39. */
  grids_hand?: number
  without_grid: string[]
  unplayable: string[]
  too_big: string[]
  swapped: string[]
  /** Not in reports from before 0.2.0. */
  left_out?: string[]
  failed: number
  missing: number
}

const TAGS_KEY = 'cratewise.usb.tags'
const CUES_KEY = 'cratewise.usb.cues'

// What to leave out is asked anew after each start: nothing goes missing from a stick by an old choice.
export const usb = $state({ picked: [] as number[], leave: 'none' as LeaveOut, tags: localStorage.getItem(TAGS_KEY) !== '0', cues: localStorage.getItem(CUES_KEY) !== '0' })

export function setTags(on: boolean): void {
  usb.tags = on
  localStorage.setItem(TAGS_KEY, on ? '1' : '0')
}

export function setCues(on: boolean): void {
  usb.cues = on
  localStorage.setItem(CUES_KEY, on ? '1' : '0')
}

/** Open the USB page, with these playlists ticked as well. */
export function exportToUsb(playlists: number[] = []): void {
  usb.picked = [...new Set([...usb.picked, ...playlists])]
  navigate('usb')
}

export function usbSummary(r: UsbResult): string {
  const lists = `${r.playlists} playlist${r.playlists === 1 ? '' : 's'}`
  const grids = r.without_grid.length ? ` (${r.without_grid.length} without beat grid)` : ''
  const cues = r.with_cues ? `, ${r.with_cues.toLocaleString()} with cues` : ''
  return `${lists}, ${r.tracks.toLocaleString()} song${r.tracks === 1 ? '' : 's'}${cues}${grids}`
}
