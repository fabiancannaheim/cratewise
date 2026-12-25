// Library table columns. `sort` is the API's sort name (null = not sortable).

import type { Track } from './api'
import * as f from './format'
import { showKey } from './keys'

/** The column shows two genre names, then "+n" (Q-G6). */
function shortGenres(names: string | null): string {
  if (!names) return ''
  const all = names.split(', ')
  return all.length > 2 ? `${all.slice(0, 2).join(', ')} +${all.length - 2}` : all.join(', ')
}

export type Column = {
  id: string
  label: string
  width: number
  sort: string | null
  align?: 'right' | 'center'
  value: (t: Track) => string
  title?: (t: Track) => string
  /** Drawn as a picture / chip / meter instead of plain text (TrackTable). */
  kind?: 'art' | 'key' | 'energy' | 'quality' | 'format'
}

export const COLUMNS: Column[] = [
  { id: 'art', label: 'Cover', width: 40, sort: null, align: 'center', kind: 'art', value: () => '' },
  { id: 'artist', label: 'Artist', width: 200, sort: 'artist', value: (t) => t.artist ?? '' },
  { id: 'title', label: 'Title', width: 240, sort: 'title', value: (t) => t.title ?? t.filename },
  { id: 'mix', label: 'Mix', width: 140, sort: 'mix', value: (t) => t.mix ?? '' },
  { id: 'bpm', label: 'BPM', width: 64, sort: 'bpm', align: 'right', value: (t) => f.bpm(t.bpm) },
  { id: 'key', label: 'Key', width: 62, sort: 'key', align: 'center', kind: 'key', value: (t) => showKey(t.key_camelot) },
  {
    id: 'duration',
    label: 'Time',
    width: 64,
    sort: 'duration',
    align: 'right',
    value: (t) => f.duration(t.duration_s),
  },
  {
    id: 'format',
    label: 'Format',
    width: 64,
    sort: 'format',
    kind: 'format',
    value: (t) => (t.ext ?? '').toUpperCase(),
  },
  { id: 'bitrate', label: 'Bitrate', width: 80, sort: 'bitrate', align: 'right', value: (t) => f.bitrate(t) },
  {
    id: 'quality',
    label: 'Quality',
    width: 66,
    sort: 'quality',
    align: 'center',
    kind: 'quality',
    value: (t) => (t.quality_verdict ? (f.VERDICTS[t.quality_verdict]?.label ?? t.quality_verdict) : ''),
  },
  { id: 'year', label: 'Year', width: 56, sort: 'year', align: 'right', value: (t) => (t.year ? String(t.year) : '') },
  { id: 'label', label: 'Label', width: 140, sort: 'label', value: (t) => t.label ?? '' },
  {
    id: 'genre',
    label: 'Genre',
    width: 150,
    sort: 'genre',
    value: (t) => shortGenres(t.genre_names),
    title: (t) => t.genre_names ?? '',
  },
  { id: 'added', label: 'Added', width: 90, sort: 'added', value: (t) => f.fileDate(t.mtime_ns) },
  // Off by default:
  { id: 'genre_tag', label: 'Genre tag', width: 120, sort: 'genre_tag', value: (t) => t.genre_tag ?? '' },
  { id: 'album', label: 'Album', width: 160, sort: 'album', value: (t) => t.album ?? '' },
  {
    id: 'energy',
    label: 'Energy',
    width: 64,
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

export const DEFAULT_VISIBLE = [
  'art',
  'artist',
  'title',
  'mix',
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

/** `v`: layout version. 2 = knows the cover column (added by default, U3). */
export type ColumnLayout = { visible: string[]; widths: Record<string, number>; v?: number }
export const LAYOUT_VERSION = 2

export const COLUMN_BY_ID = new Map(COLUMNS.map((c) => [c.id, c]))
