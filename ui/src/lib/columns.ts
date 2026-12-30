// Library table columns. `sort` is the API's sort name (null = not sortable).

import type { Track } from './api'
import { counts } from './cues.svelte'
import * as f from './format'
import type { Dim } from './space/dims.svelte'
import { showKey } from './keys'

/** The column shows two genre names, then "+n" (Q-G6). */
function shortGenres(names: string | null): string {
  if (!names) return ''
  const all = names.split(', ')
  return all.length > 2 ? `${all.slice(0, 2).join(', ')} +${all.length - 2}` : all.join(', ')
}

const bars = (n: number | null) => (n === null ? '' : String(n))

export type Column = {
  id: string
  label: string
  width: number
  sort: string | null
  align?: 'right' | 'center'
  value: (t: Track) => string
  title?: (t: Track) => string
  /** Not my own word: written paler. */
  borrowed?: (t: Track) => boolean
  /** Drawn as a picture / chip / meter instead of plain text (TrackTable). */
  kind?: 'art' | 'song' | 'wave' | 'key' | 'energy' | 'quality' | 'format' | 'place'
  /** What it shows of the measured values (`dims` of a row). */
  dim?: string
}

/** These have a column of their own. */
const HAVE = new Set(['bpm', 'energy', 'year', 'length', 'breaks', 'intro', 'outro'])
export const hasOwnColumn = (key: string) => HAVE.has(key)
/** A column for anything songs are measured by, e.g. "dim_dark". */
export function dimColumn(d: Dim): Column {
  const id = `dim_${d.key}`
  const n = (t: Track) => t.dims?.[d.key] ?? null
  const text = (t: Track) => {
    const v = n(t)
    return v === null ? '' : String(Math.round(d.place ? v * 100 : v))
  }
  return {
    id,
    label: d.name,
    width: Math.max(d.place ? 88 : 64, d.name.length * 7 + 26),
    sort: id,
    align: d.place ? undefined : 'right',
    kind: d.place ? 'place' : undefined,
    dim: d.key,
    value: text,
    title: (t) => (n(t) === null ? '' : d.place ? `${d.name}: more than ${text(t)} % of your library (${d.low} to ${d.high})` : `${d.name}: ${text(t)} ${d.unit}`),
  }
}

export const COLUMNS: Column[] = [
  { id: 'art', label: 'Cover', width: 48, sort: null, align: 'center', kind: 'art', value: () => '' },
  // Title and artist in one: what a row is about.
  { id: 'song', label: 'Song', width: 230, sort: 'title', kind: 'song', value: (t) => t.title ?? t.filename },
  { id: 'artist', label: 'Artist', width: 142, sort: 'artist', value: (t) => t.artist ?? '' },
  { id: 'title', label: 'Title', width: 170, sort: 'title', value: (t) => t.title ?? t.filename },
  { id: 'mix', label: 'Mix', width: 122, sort: 'mix', value: (t) => t.mix ?? '' },
  { id: 'wave', label: 'Waveform', width: 96, sort: null, kind: 'wave', value: () => '' },
  { id: 'bpm', label: 'BPM', width: 54, sort: 'bpm', align: 'right', value: (t) => f.bpm(t.bpm) },
  { id: 'key', label: 'Key', width: 46, sort: 'key', kind: 'key', value: (t) => showKey(t.key_camelot) },
  {
    id: 'duration',
    label: 'Length',
    width: 50,
    sort: 'duration',
    align: 'right',
    value: (t) => f.duration(t.duration_s),
  },
  {
    id: 'format',
    label: 'Format',
    width: 56,
    sort: 'format',
    kind: 'format',
    value: (t) => (t.ext ?? '').toUpperCase(),
  },
  { id: 'bitrate', label: 'Quality', width: 62, sort: 'bitrate', align: 'right', value: (t) => f.bitrate(t) },
  {
    id: 'quality',
    label: 'Sound',
    width: 48,
    sort: 'quality',
    align: 'center',
    kind: 'quality',
    value: (t) => (t.quality_verdict ? (f.VERDICTS[t.quality_verdict]?.label ?? t.quality_verdict) : ''),
  },
  { id: 'year', label: 'Year', width: 46, sort: 'year', align: 'right', value: (t) => (t.year ? String(t.year) : '') },
  { id: 'label', label: 'Label', width: 128, sort: 'label', value: (t) => t.label ?? '' },
  {
    id: 'genre',
    label: 'Genre',
    width: 140,
    sort: 'genre',
    value: (t) => shortGenres(t.genre_names),
    title: (t) => (t.genre_names ? (t.genre_own ? `${t.genre_names}: your word` : `${t.genre_names}: borrowed from the file or Discogs`) : ''),
    borrowed: (t) => !t.genre_own,
  },
  { id: 'added', label: 'Added', width: 82, sort: 'added', value: (t) => f.fileDate(t.mtime_ns) },
  // Off by default:
  { id: 'genre_public', label: 'Public genre', width: 140, sort: 'genre_public', value: (t) => shortGenres(t.genre_public ?? null), title: (t) => t.genre_public ?? '' },
  { id: 'genre_tag', label: 'Genre tag', width: 120, sort: 'genre_tag', value: (t) => t.genre_tag ?? '' },
  { id: 'cues', label: 'Cues', width: 52, sort: 'cues', align: 'right', value: (t) => (counts.of[t.id] ? String(counts.of[t.id]) : '') },
  { id: 'album', label: 'Album', width: 160, sort: 'album', value: (t) => t.album ?? '' },
  {
    id: 'energy',
    label: 'Energy',
    width: 52,
    sort: 'energy',
    align: 'center',
    kind: 'energy',
    value: (t) => f.energy(t.energy),
  },
  { id: 'lufs', label: 'LUFS', width: 64, sort: 'lufs', align: 'right', value: (t) => f.num(t.lufs) },
  {
    id: 'cutoff',
    label: 'Cutoff',
    width: 72,
    sort: 'cutoff',
    align: 'right',
    value: (t) => (t.cutoff_hz ? `${(t.cutoff_hz / 1000).toFixed(1)}k` : ''),
  },
  { id: 'intro', label: 'Intro', width: 60, sort: 'intro', align: 'right', value: (t) => bars(t.intro_bars), title: (t) => (t.intro_bars === null ? '' : `Intro: ${t.intro_bars} bars`) },
  { id: 'bass_in', label: 'Bass in', width: 66, sort: 'bass_in', align: 'right', value: (t) => bars(t.bass_in_bars), title: (t) => (t.bass_in_bars === null ? '' : `The bass comes in after ${t.bass_in_bars} bars`) },
  { id: 'breaks', label: 'Breaks', width: 62, sort: 'breaks', align: 'right', value: (t) => bars(t.breaks) },
  { id: 'outro', label: 'Outro', width: 60, sort: 'outro', align: 'right', value: (t) => bars(t.outro_bars), title: (t) => (t.outro_bars === null ? '' : `Outro: ${t.outro_bars} bars`) },
  { id: 'size', label: 'Size', width: 72, sort: 'size', align: 'right', value: (t) => f.bytes(t.size_bytes) },
  {
    id: 'tag_bpm',
    label: 'Tag BPM',
    width: 70,
    sort: null,
    align: 'right',
    value: (t) => f.bpm(t.tag_bpm),
  },
  { id: 'tag_key', label: 'Tag key', width: 70, sort: null, value: (t) => t.tag_key ?? '' },
  { id: 'filename', label: 'File name', width: 260, sort: 'filename', value: (t) => t.filename },
  { id: 'path', label: 'Path', width: 360, sort: 'path', value: (t) => t.path },
]

export const DEFAULT_VISIBLE = ['art', 'song', 'bpm', 'key', 'energy', 'genre', 'duration']

/** The columns before version 4: who never changed them gets the new ones. */
const OLD_DEFAULT = [
  'art',
  'artist',
  'title',
  'mix',
  'wave',
  'bpm',
  'key',
  'energy',
  'duration',
  'format',
  'bitrate',
  'quality',
  'year',
  'label',
  'genre',
  'added',
]

/** `v`: layout version. 2 = knows the cover column, 3 = the waveform column and the narrower
 * widths of the Deck design, 4 = title and artist in one column and fewer columns. Older layouts get the new column once (upgradeLayout). */
export type ColumnLayout = { visible: string[]; widths: Record<string, number>; v?: number }
export const LAYOUT_VERSION = 4

export const COLUMN_BY_ID = new Map(COLUMNS.map((c) => [c.id, c]))

/** A saved layout, brought up to date: columns the user removed since stay removed. */
export function upgradeLayout(saved: Partial<ColumnLayout>): ColumnLayout {
  let visible = [...(saved.visible ?? [])]
  const v = saved.v ?? 1
  if (v < 2 && !visible.includes('art')) visible = ['art', ...visible]
  if (v < 3 && !visible.includes('wave')) {
    const after = ['mix', 'title', 'artist'].map((id) => visible.indexOf(id)).find((i) => i >= 0) ?? visible.length - 1
    visible.splice(after + 1, 0, 'wave')
  }
  if (v < 4 && visible.join() === OLD_DEFAULT.join()) return { visible: DEFAULT_VISIBLE, widths: {}, v: LAYOUT_VERSION }
  return { visible, widths: v < 3 ? {} : (saved.widths ?? {}), v: LAYOUT_VERSION }
}
