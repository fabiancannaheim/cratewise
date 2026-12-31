// Small hand-written client for the Python API (see src/cratewise/api/routes).

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message)
  }
}

type Params = Record<string, string | number | boolean | string[] | null | undefined>

export function queryString(params: Params): string {
  const qs = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v === null || v === undefined || v === '') continue
    if (Array.isArray(v)) {
      if (v.length) qs.set(k, v.join(','))
    } else qs.set(k, String(v))
  }
  const s = qs.toString()
  return s ? `?${s}` : ''
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {}
  // Every request that changes something carries this header (CSRF guard, D-017).
  if (method !== 'GET') headers['X-Cratewise'] = '1'
  const raw = body instanceof Blob
  if (body !== undefined) headers['Content-Type'] = raw ? 'application/octet-stream' : 'application/json'
  const text = body === undefined || raw ? undefined : JSON.stringify(body)
  const resp = await fetch(path, {
    method,
    headers,
    body: raw ? body : text,
    // A change is still saved when the page closes right after it. Browsers allow that up to 64 KB.
    keepalive: method !== 'GET' && !raw && (text?.length ?? 0) < 20_000,
  })
  if (!resp.ok) {
    let msg = `${resp.status} ${resp.statusText}`
    try {
      const data = await resp.json()
      if (typeof data.detail === 'string') msg = data.detail
      else if (typeof data.detail?.message === 'string') msg = data.detail.message
      else if (Array.isArray(data.detail)) msg = data.detail.map((d: { msg: string }) => d.msg).join('; ')
    } catch {
      /* not JSON */
    }
    throw new ApiError(resp.status, msg)
  }
  return (await resp.json()) as T
}

export const api = {
  get: <T>(path: string, params: Params = {}) => request<T>('GET', path + queryString(params)),
  post: <T>(path: string, body?: unknown) => request<T>('POST', path, body ?? {}),
  put: <T>(path: string, body: unknown) => request<T>('PUT', path, body),
  patch: <T>(path: string, body: unknown) => request<T>('PATCH', path, body),
  del: <T>(path: string) => request<T>('DELETE', path),
  /** The bytes of a file. */
  send: <T>(path: string, file: Blob) => request<T>('POST', path, file),
}

/** Fetch a file from the API and hand it to the browser as a download (saved in the
 * Downloads folder). Returns the response headers (counts the server reports). */
export async function download(path: string, params: Params = {}): Promise<Headers> {
  return save(await fetch(path + queryString(params)))
}

/** The same for a file that is made from what is sent along. */
export async function saveFrom(path: string, body: unknown): Promise<Headers> {
  const headers = { 'X-Cratewise': '1', 'Content-Type': 'application/json' }
  return save(await fetch(path, { method: 'POST', headers, body: JSON.stringify(body) }))
}

async function save(resp: Response): Promise<Headers> {
  if (!resp.ok) {
    let msg = `${resp.status} ${resp.statusText}`
    try {
      const data = await resp.json()
      if (typeof data.detail === 'string') msg = data.detail
      else if (typeof data.detail?.message === 'string') msg = data.detail.message
    } catch {
      /* not JSON */
    }
    throw new ApiError(resp.status, msg)
  }
  const cd = resp.headers.get('Content-Disposition') ?? ''
  const star = /filename\*=UTF-8''([^;]+)/i.exec(cd)
  const plain = /filename="([^"]+)"/i.exec(cd)
  const name = star ? decodeURIComponent(star[1]) : (plain?.[1] ?? 'download')
  saveBlob(await resp.blob(), name)
  return resp.headers
}
/** Puts it into the downloads folder. */
export function saveBlob(blob: Blob, name: string): void {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  document.body.append(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 10_000)
}

export function errorText(e: unknown): string {
  return e instanceof Error ? e.message : String(e)
}

// ------------------------------------------------------------------- types

export type Track = {
  id: number
  /** Measured values, if the list asked for them (`show`). */
  dims?: Record<string, number | null>
  root_id: number
  path: string
  rel_path: string | null
  filename: string
  ext: string | null
  size_bytes: number | null
  status: string
  first_seen_at: string | null
  mtime_ns: number | null
  codec: string | null
  is_lossless: number | null
  bitrate_kbps: number | null
  bitrate_mode: string | null
  sample_rate: number | null
  bit_depth: number | null
  duration_s: number | null
  artist: string | null
  title: string | null
  mix: string | null
  album: string | null
  label: string | null
  year: number | null
  genre_tag: string | null
  genre_names: string | null
  /** 1: the genres are my own word. 0: borrowed from the file or Discogs, or none. */
  genre_own?: number | null
  /** What the file and Discogs call it, whatever I said. */
  genre_public?: string | null
  tag_bpm: number | null
  tag_key: string | null
  has_artwork: number | null
  bpm: number | null
  key_camelot: string | null
  energy: number | null
  lufs: number | null
  quality_verdict: string | null
  cutoff_hz: number | null
  intro_bars: number | null
  kick_hz: number | null
  kick_ms: number | null
  /** Cents from 440 Hz. */
  tuning: number | null
  bass_in_bars: number | null
  breaks: number | null
  outro_bars: number | null
}

export type TrackPage = { items: Track[]; total: number; limit: number; offset: number }

export type AnalysisRun = {
  analyzer: string
  version: number
  status: string
  error: string | null
  ran_at: string | null
  duration_ms: number | null
  extra: Record<string, unknown> | null
}

export type Reason = { text: string; points: number }

export type DuplicateMember = {
  id: number
  path: string
  filename: string
  ext: string | null
  codec: string | null
  status: string
  size_bytes: number | null
  is_lossless: number | null
  bitrate_kbps: number | null
  bitrate_mode: string | null
  sample_rate: number | null
  bit_depth: number | null
  duration_s: number | null
  artist: string | null
  title: string | null
  mix: string | null
  label: string | null
  year: number | null
  has_artwork: number | null
  cutoff_hz: number | null
  quality_verdict: string | null
  bpm: number | null
  key_camelot: string | null
  rel_path: string | null
  score: number | null
  reasons: Reason[]
}

export type DuplicateGroup = {
  id: number
  kind: 'exact' | 'same_audio' | 'same_metadata'
  confidence: number | null
  keeper_track_id: number | null
  keeper_source: 'auto' | 'user'
  status: 'open' | 'resolved' | 'ignored'
  size_bytes: number
  reclaimable_bytes: number
  members: DuplicateMember[]
}

export type DuplicateSummary = {
  counts: Record<'open' | 'resolved' | 'ignored', Record<string, number>>
  reclaimable_bytes: number
  extra_files: number
  freed_bytes: number
}

/** One file of an upgrade: what decides which is better. */
export type UpgradeFile = {
  id: number
  path: string
  filename: string
  ext: string | null
  is_lossless: number | null
  bitrate_kbps: number | null
  bitrate_mode: string | null
  bit_depth: number | null
  duration_s: number | null
  artist: string | null
  title: string | null
  mix: string | null
  cutoff_hz: number | null
  quality_verdict: string | null
  problems: string[]
}
export type Upgrade = {
  group_id: number
  level: 'ready' | 'look' | 'no'
  gains: string[]
  against: string[]
  wanted: boolean
  new: UpgradeFile
  old: UpgradeFile[]
}
/** A song the user has, but wants a better copy of. */
export type WantedCopy = {
  id: number
  artist: string | null
  title: string
  mix: string | null
  duration_s: number | null
  bpm: number | null
  key_camelot: string | null
  ext: string | null
  bitrate_kbps: number | null
  is_lossless: number | null
  problems: string[]
  found: Upgrade['level'] | null
  text: string
  query: string
  beatport: string
  bandcamp: string
}

export type IssueItem = {
  id: number
  track_id: number
  kind: string
  severity: 'info' | 'warning' | 'problem'
  details: { text?: string; [key: string]: unknown }
  status: string
  path: string
  filename: string
  ext: string | null
  artist: string | null
  title: string | null
  mix: string | null
  bitrate_kbps: number | null
  duration_s: number | null
  quality_verdict: string | null
  size_bytes: number | null
  /** Suggested fix for missing tags: another copy's tags, the Beatport page. */
  suggestion?: {
    from_copy?: { track_id: number; artist: string; title: string; mix: string | null }
    beatport_id?: string
  }
}

/** Club check of playlists (POST /api/playlists/check). */
export type ClubFound = {
  id: number
  artist: string | null
  title: string
  mix: string | null
  duration_s: number | null
  level: 'problem' | 'look'
  /** The playlist's own file, when the player can't play that and this copy goes on the stick. */
  instead_of: number | null
  reasons: { kind: string; text: string; at: number | null }[]
}
export type ClubCheck = { tracks: number; ready: number; unchecked: number[]; found: ClubFound[] }

export type IssueKind = { kind: string; label: string; severity: string; open: number; ignored: number }

export type Plan = {
  plan_id: string | null
  batch_id: string
  label: string
  folder: string
  count: number
  total_bytes: number
  moves: { track_id: number; src: string; dst: string; size_bytes: number; cross_volume: boolean; note: string | null }[]
  skipped: { track_id: number; path: string | null; reason: string }[]
  groups: number[]
  warnings: string[]
}

export type Batch = {
  batch_id: string
  action: string
  label: string | null
  folder: string | null
  groups: number[]
  created_at: string
  files: number
  bytes: number
  applied: number
  failed: number
  undone: number
  busy: number
  bytes_in_quarantine: number
}

export type BatchFile = {
  id: number
  track_id: number | null
  src_path: string
  dst_path: string
  status: string
  error: string | null
  size_bytes: number | null
  applied_at: string | null
  undone_at: string | null
  restored_path: string | null
  artist: string | null
  title: string | null
  mix: string | null
}

export type TrackDetail = Track & {
  [key: string]: unknown
  key: string | null
  bpm_confidence: number | null
  key_confidence: number | null
  peak_db: number | null
  clipping_ratio: number | null
  container: string | null
  channels: number | null
  album_artist: string | null
  catalog_no: string | null
  comment: string | null
  isrc: string | null
  has_fingerprint: boolean
  analysis_runs: AnalysisRun[]
  issues: { id: number; kind: string; severity: string; details: { text?: string } | null; status: string }[]
  duplicate_groups: {
    id: number
    kind: string
    confidence: number | null
    keeper_track_id: number | null
    status: string
    members: DuplicateMember[]
  }[]
  /** Playlists in which this file stands for a song (owned / other edit / to check). */
  playlists?: {
    id: number
    name: string
    source: string
    image_url: string | null
    positions: number[]
    status: MatchStatus
  }[]
}

export type Job = {
  id: number
  kind: string
  params: Record<string, unknown>
  status: string
  total: number | null
  done: number
  errors: number
  message: string | null
  created_at: string
  started_at: string | null
  finished_at: string | null
  result: Record<string, unknown> | null
}

export type JobError = {
  id: number
  track_id: number | null
  path: string | null
  analyzer: string | null
  error: string | null
  at: string
}

export type Root = {
  id: number
  path: string
  added_at: string
  enabled: boolean
  track_count: number
}

export type Counted<T = string> = { value: T; n: number }

export type Stats = {
  totals: { tracks: number; size_bytes: number; duration_s: number; lossless: number; analyzed: number }
  formats: Counted[]
  quality: Counted[]
  bpm: Counted<number>[]
  keys: Counted[]
  year_released: Counted<number>[]
  year_added: Counted<number>[]
  problems: {
    fake_lossless: number
    low_bitrate: number
    suspicious: number
    missing_tags: number
    duplicate_groups: number
    reclaimable_bytes: number
    open_issues: number
  }
}

export type Insights = {
  health: { tracks: number; clean: number; extra_copies: number; not_analyzed: number }
  genres: Counted[]
  labels: Counted[]
  added_by_month: Counted[]
  /** [genre id (0 = none), BPM, energy step 0-9 or null, tracks]: each track once, for its strongest genre */
  tempo: [number, number, number | null, number][]
  /** [genre id (0 = none), year, tracks] */
  year_genre: [number, number, number][]
}

/** One detail over the whole library (GET /api/stats/filled). */
export type FilledRow = {
  field: string
  label: string
  total: number
  file: number
  filled: Record<string, number>
  missing: number
  waiting: number
}

export type Config = {
  library: { quarantine_dir: string; exclude_globs: string[] }
  analysis: { workers: number; analyze_seconds: number }
  cleanup: { preferred_formats: string[]; preferred_folders: string[] }
  server: { port: number; open_browser: boolean }
  updates: { check: boolean }
}

export type Settings = {
  config: Config | null
  config_error: string | null
  auto_workers: number
  paths: { config_file: string; database: string; logs: string }
  binaries: Record<string, { path: string | null; version: string | null }>
}

export type FolderList = {
  path: string | null
  parent: string | null
  folders: { name: string; path: string }[]
  files: { name: string; path: string }[]
}

// ------------------------------------------------------------------- playlists (v2)

export type SpotifyStatus = {
  client_id: string
  redirect_uri: string
  connected: boolean
  user: string | null
  needs_reconnect: boolean
}

export type SpotifyPlaylist = {
  id: string
  name: string
  owner: string | null
  tracks: number
  image_url: string | null
  url: string | null
  imported_id: number | null
  changed: boolean
}

export type Playlist = {
  id: number
  /** `own`: made in Cratewise, each entry names one file. */
  source: 'own' | 'spotify' | 'spotify_liked' | 'csv'
  source_id: string | null
  name: string
  owner: string | null
  description: string | null
  url: string | null
  image_url: string | null
  snapshot_id: string | null
  track_count: number
  imported_at: string
  counts?: MatchCounts | null
  /** Up to four owned files with artwork, for a cover mosaic. */
  covers?: number[]
  /** Energy of the owned songs in order, 0 to 1, at most 24 steps. */
  shape?: number[]
  /** Length of the owned songs together. */
  seconds?: number
}

export type PlaylistItem = {
  position: number
  external_id: string | null
  artist: string | null
  artists: string[]
  title: string | null
  mix: string | null
  album: string | null
  isrc: string | null
  duration_s: number | null
  url: string | null
  added_at: string | null
}

export type MatchStatus = 'owned' | 'owned_edit' | 'uncertain' | 'missing'
export type MatchCounts = Record<MatchStatus, number>

export type MatchedFile = {
  id: number
  artist: string
  title: string
  mix: string | null
  duration_s: number | null
  ext: string
  is_lossless: number | null
  bitrate_kbps: number | null
  path: string
  bpm?: number | null
  key_camelot?: string | null
  energy?: number | null
  has_artwork?: number | null
}

export type PlaylistMatch = {
  status: MatchStatus
  source: 'auto' | 'user'
  reason: string
  track: MatchedFile | null
  others: (MatchedFile & { relation: string })[]
}

export type MatchedItem = PlaylistItem & { match: PlaylistMatch }

/** A song to buy (M10): search links and "you own another version". */
export type MissingRow = {
  position: number
  status: MatchStatus
  label: string
  query: string
  beatport: string
  bandcamp: string
  other_version: string | null
}
/** How well neighbouring tracks go together, in one order (M32). */
export type OrderQuality = { key_clashes: number; tempo_jumps: number; artist_repeats: number; energy_step: number | null }
export type SuggestedOrder = { positions: number[]; before: OrderQuality; after: OrderQuality }
export type PlaylistDetail = Playlist & { items: MatchedItem[]; counts: MatchCounts }
