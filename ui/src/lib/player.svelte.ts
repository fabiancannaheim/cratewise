// One preview player for the whole app.

import type { Track } from './api'

type Playing = Pick<Track, 'id' | 'artist' | 'title' | 'mix' | 'duration_s'>

export const player = $state<{
  track: Playing | null
  playing: boolean
  loading: boolean
  time: number
  duration: number
  error: string | null
}>({ track: null, playing: false, loading: false, time: 0, duration: 0, error: null })

const audio = new Audio()
audio.preload = 'auto'
audio.addEventListener('timeupdate', () => (player.time = audio.currentTime))
audio.addEventListener('durationchange', () => (player.duration = audio.duration || 0))
audio.addEventListener('playing', () => {
  player.playing = true
  player.loading = false
})
audio.addEventListener('pause', () => (player.playing = false))
audio.addEventListener('waiting', () => (player.loading = true))
audio.addEventListener('ended', () => (player.playing = false))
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

export function play(track: Playing, startAt = 0): void {
  if (player.track?.id === track.id) {
    if (audio.paused) void audio.play()
    else audio.pause()
    return
  }
  player.track = track
  player.error = null
  player.loading = true
  player.time = 0
  player.duration = track.duration_s ?? 0
  audio.src = `/api/tracks/${track.id}/audio`
  audio.currentTime = startAt
  audio.play().catch(() => {
    /* reported by the error event */
  })
}

export function toggle(): void {
  if (!player.track) return
  if (audio.paused) void audio.play()
  else audio.pause()
}

export function seek(seconds: number): void {
  if (!player.track) return
  audio.currentTime = Math.max(0, Math.min(seconds, player.duration || seconds))
}

export function stop(): void {
  audio.pause()
  audio.removeAttribute('src')
  audio.load()
  player.track = null
  player.playing = false
}
