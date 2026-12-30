// One preview player for the whole app.

import type { Track } from './api'

export type Playing = Pick<Track, 'id' | 'artist' | 'title' | 'mix' | 'duration_s'> &
  Partial<Pick<Track, 'bpm' | 'key_camelot' | 'energy' | 'has_artwork'>>

/** The list the track was started from, for previous / next. */
export type Neighbours = (id: number, step: 1 | -1) => Playing | undefined

const VOLUME_KEY = 'cratewise.volume'

export const player = $state<{
  track: Playing | null
  playing: boolean
  loading: boolean
  time: number
  duration: number
  error: string | null
  volume: number
  muted: boolean
  hasPrev: boolean
  hasNext: boolean
}>({
  track: null,
  playing: false,
  loading: false,
  time: 0,
  duration: 0,
  error: null,
  volume: Number(localStorage.getItem(VOLUME_KEY) ?? 0.85),
  muted: false,
  hasPrev: false,
  hasNext: false,
})

let neighbours: Neighbours | null = null

const audio = new Audio()
audio.preload = 'auto'
audio.volume = player.volume
audio.addEventListener('timeupdate', () => (player.time = audio.currentTime))
audio.addEventListener('durationchange', () => {
  if (Number.isFinite(audio.duration) && audio.duration > 0) player.duration = audio.duration
})
let sounded = false // up to now, without a pause in between
audio.addEventListener('playing', () => {
  sounded = true
  player.playing = true
  player.loading = false
})
audio.addEventListener('pause', () => {
  player.playing = false
  if (!audio.ended) sounded = false
})
audio.addEventListener('waiting', () => (player.loading = true))
audio.addEventListener('ended', () => {
  player.playing = false
  // A paused song moved to its end also "ended": it stays where it was put.
  if (!sounded) return
  sounded = false
  if (!next()) seek(0)
})
audio.addEventListener('error', async () => {
  player.loading = false
  player.playing = false
  if (!player.track) return
  // The <audio> element hides the reason; ask the server for its message.
  try {
    const resp = await fetch(`/api/tracks/${player.track.id}/audio`, { headers: { Range: 'bytes=0-0' } })
    player.error = resp.ok ? "The browser can't play this file." : ((await resp.json()).detail ?? resp.statusText)
  } catch {
    player.error = "Can't reach the server."
  }
})

function updateNeighbours(): void {
  const id = player.track?.id
  player.hasPrev = id !== undefined && !!neighbours?.(id, -1)
  player.hasNext = id !== undefined && !!neighbours?.(id, 1)
}

/** Neighbours for a plain list of tracks. */
export function fromList(list: Playing[]): Neighbours {
  return (id, step) => {
    const i = list.findIndex((t) => t.id === id)
    return i < 0 ? undefined : list[i + step]
  }
}

/** Play a track (or pause / resume it if it's the current one). */
export function play(track: Playing, opts: { startAt?: number; list?: Neighbours } = {}): void {
  if (opts.list) neighbours = opts.list
  if (player.track?.id === track.id) {
    if (audio.paused) void audio.play()
    else audio.pause()
    return
  }
  player.track = track
  player.error = null
  player.loading = true
  player.time = opts.startAt ?? 0
  player.duration = track.duration_s ?? 0
  audio.src = `/api/tracks/${track.id}/audio`
  audio.currentTime = opts.startAt ?? 0
  audio.play().catch(() => {
    /* reported by the error event */
  })
  updateNeighbours()
}

/** Put a song in the player without starting it, as audio that can jump to an exact moment. */
export function load(track: Playing): void {
  audio.pause()
  neighbours = null
  player.track = track
  player.error = null
  player.loading = false
  player.playing = false
  player.time = 0
  player.duration = track.duration_s ?? 0
  audio.src = `/api/tracks/${track.id}/audio?exact=true`
  updateNeighbours()
}

export function pause(): void {
  audio.pause()
}

export function resume(): void {
  if (player.track) audio.play().catch(() => {})
}

export function toggle(): void {
  if (!player.track) return
  if (audio.paused) void audio.play()
  else audio.pause()
}

/** The exact position right now (smoother than player.time, for animations). */
export function currentTime(): number {
  return player.track ? audio.currentTime : 0
}

export function seek(seconds: number): void {
  if (!player.track) return
  const t = Math.max(0, Math.min(seconds, player.duration || seconds))
  audio.currentTime = t
  player.time = t
}

export function skip(delta: number): void {
  seek(audio.currentTime + delta)
}

export function next(): boolean {
  const t = player.track && neighbours?.(player.track.id, 1)
  if (!t) return false
  play(t)
  return true
}

export function previous(): void {
  // Like every music player: back to the start first, the previous track only near it.
  if (audio.currentTime > 3 || !player.track) return seek(0)
  const t = neighbours?.(player.track.id, -1)
  if (t) play(t)
  else seek(0)
}

export function setVolume(v: number): void {
  player.volume = Math.max(0, Math.min(1, v))
  player.muted = false
  audio.muted = false
  audio.volume = player.volume
  localStorage.setItem(VOLUME_KEY, String(player.volume))
}

export function toggleMute(): void {
  player.muted = !player.muted
  audio.muted = player.muted
}

export function stop(): void {
  audio.pause()
  audio.removeAttribute('src')
  audio.load()
  player.track = null
  player.playing = false
  player.hasPrev = player.hasNext = false
}
