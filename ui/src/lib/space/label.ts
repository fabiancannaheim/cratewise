// Words on a land in 3D: with a halo, and along its two near edges what the directions mean.
import type { Look } from '../../components/charts/Ground.svelte'
import { place, project, type Camera } from './camera'
import { dim, marks, type Axis } from './dims.svelte'
import type { Rgb } from './gl'
import { ink } from './paint'

/** `part`: not the whole direction, only the piece where the songs are. */
export type Side = Axis & { part?: boolean }

export function write(g: CanvasRenderingContext2D, look: Look, text: string, x: number, y: number, color: Rgb) {
  g.strokeStyle = ink(look.bg, 0.85)
  g.lineWidth = 4
  g.strokeText(text, x, y)
  g.fillStyle = ink(color)
  g.fillText(text, x, y)
}

export function axes(g: CanvasRenderingContext2D, c: Camera, look: Look, x: Side, y: Side) {
  g.textAlign = 'center'
  for (const [a, across] of [[x, true], [y, false]] as [Side, boolean][]) {
    if (a.key.startsWith('sound_')) continue
    const p = (t: number, side: number, off: number) => project(c, across ? place(t, side + (side ? off : -off)) : place(side + (side ? off : -off), t))
    const side = p(0.5, 0, 0)[2] <= p(0.5, 1, 0)[2] + 1e-6 ? 0 : 1
    const long = Math.hypot(p(1, side, 0)[0] - p(0, side, 0)[0], p(1, side, 0)[1] - p(0, side, 0)[1])
    if (long < 90) continue
    for (const k of marks(a, long)) {
      const q = p(k.at, side, across ? 0.13 : 0.09)
      write(g, look, a.part && dim(a.key).place ? `towards ${k.text}` : k.text, Math.max(40, Math.min(c.w - 40, q[0])), q[1] + 8, look.muted)
    }
  }
}
