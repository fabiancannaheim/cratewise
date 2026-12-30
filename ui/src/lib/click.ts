// A click on every beat of the grid while the song plays, higher on the first of a bar: to hear whether the grid fits.
import { currentTime, player } from './player.svelte'
import type { Beats } from './cues.svelte'

const AHEAD = 0.12 // seconds

/** `beats` is asked again and again, so a grid that moves is heard at once. Returns what ends it. */
export function clicking(beats: () => Beats['beats']): () => void {
  const ctx = new AudioContext()
  void ctx.resume()
  let last = -1 // ms in the song
  const sound = (when: number, one: boolean) => {
    const o = ctx.createOscillator()
    const g = ctx.createGain()
    o.frequency.value = one ? 1900 : 1250
    g.gain.setValueAtTime(player.muted ? 0 : 0.5 * Math.max(0.2, player.volume), when)
    g.gain.exponentialRampToValueAtTime(0.001, when + 0.035)
    o.connect(g).connect(ctx.destination)
    o.start(when)
    o.stop(when + 0.04)
  }
  const timer = setInterval(() => {
    if (!player.playing) return void (last = -1)
    const now = currentTime() * 1000
    if (last > now + AHEAD * 1000 || last < now - 1000) last = now // jumped
    for (const [ms, n] of beats()) {
      // A beat that only moved a little isn't heard twice.
      if (ms <= last + 40 && last !== now) continue
      if (ms < now) continue
      if (ms > now + AHEAD * 1000) break
      sound(ctx.currentTime + (ms - now) / 1000, n === 1)
      last = ms
    }
  }, 25)
  return () => {
    clearInterval(timer)
    void ctx.close()
  }
}
