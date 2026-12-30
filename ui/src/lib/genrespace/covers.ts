// Close up, a light turns into its cover (without one: into a record in its colour). Drawn on a sheet of its own over
// the picture of the graphics chip: never more than a few hundred at once, so that is quick enough.
import { onScreen, type Rgb, type View } from './gl'
import type { Song } from './layout'

export const COVER = 0.42 // how wide a cover is in the map, from its middle
const FROM = 9 // from this size on (px), fully there a little later
const MOST = 500 // at once
const KEPT = 900 // pictures in memory
const AT_ONCE = 12 // loading

const css = (c: ArrayLike<number>, a = 1) => `color(srgb ${c[0]} ${c[1]} ${c[2]} / ${a})`

/** Lights float a little; a cover floats with its light. As in the shader. */
export function afloat(view: View, at: ArrayLike<number>, i: number, time: number): [number, number, number] {
  const seed = (i * 0.61803) % 1
  const [a, b] = [Math.sin(time * 0.35 + seed * 40) * 0.05, Math.cos(time * 0.3 + seed * 60) * 0.05]
  return onScreen(view, [0, 1, 2].map((k) => at[i * 3 + k] + view.right[k] * a + view.up[k] * b))
}

/** On the flat maps all are equally far away, but for a rounding error that would make them flicker. */
export const depth = (far: number) => Math.round(far * 1000)

export class Covers {
  #got = new Map<number, HTMLImageElement | null>() // null: on its way, or not there
  #loading = 0
  /** Something new to see. */
  constructor(private seen: () => void) {}

  #cover(s: Song): HTMLImageElement | null {
    if (!s.art) return null
    const c = this.#got.get(s.id)
    if (c) {
      // Used last, thrown away last.
      this.#got.delete(s.id)
      this.#got.set(s.id, c)
    } else if (c === undefined && this.#loading < AT_ONCE) {
      this.#loading++
      this.#got.set(s.id, null)
      const img = new Image()
      img.decoding = 'async'
      img.onload = () => {
        this.#loading--
        this.#got.set(s.id, img)
        for (const id of this.#got.keys()) {
          if (this.#got.size <= KEPT) break
          this.#got.delete(id)
        }
        this.seen()
      }
      img.onerror = () => {
        this.#loading--
        this.seen()
      }
      img.src = `/api/tracks/${s.id}/artwork?size=128`
    }
    return c ?? null
  }

  /** `there`: 0 while everything flies to a new place. `pale`: only the user's own answers glow. */
  draw(ctx: CanvasRenderingContext2D, o: { songs: Song[]; at: ArrayLike<number>; view: View; time: number; there: number; pale: boolean; skip: number; /** The one under the hand lies on top. */ top: number; hue: (s: Song) => Rgb; dpr: number }) {
    const { songs, view } = o
    ctx.setTransform(o.dpr, 0, 0, o.dpr, 0, 0)
    ctx.clearRect(0, 0, view.w, view.h)
    if (o.there <= 0) return
    const near: [number, number, number, number, number][] = []
    for (let i = 0; i < songs.length; i++) {
      const p = onScreen(view, o.at, i * 3)
      const r = (COVER * view.scale) / p[2]
      if (i === o.skip || p[2] <= 0 || r < FROM || r > view.h || p[0] < -r || p[1] < -r || p[0] > view.w + r || p[1] > view.h + r) continue
      const q = afloat(view, o.at, i, o.time)
      near.push([i === o.top ? -1 : depth(p[2]), i, q[0], q[1], r])
    }
    // The nearest ones, drawn from the back to the front.
    near.sort((a, b) => a[0] - b[0] || b[1] - a[1])
    near.length = Math.min(near.length, MOST)
    for (const [, i, x, y, r] of near.reverse()) {
      const s = songs[i]
      const img = this.#cover(s)
      // Small and without a picture it stays the light it is.
      const from = img ? FROM : FROM * 1.8
      if (r <= from) continue
      const hue = o.hue(s)
      ctx.globalAlpha = o.there * Math.min(1, (r - from) / 5) * (o.pale && !s.own ? 0.3 : 1)
      ctx.beginPath()
      ctx.arc(x, y, r, 0, Math.PI * 2)
      if (img) {
        ctx.save()
        ctx.clip()
        ctx.drawImage(img, x - r, y - r, r * 2, r * 2)
        ctx.restore()
      } else {
        ctx.fillStyle = css([0.07, 0.075, 0.08])
        ctx.fill()
        ctx.strokeStyle = css([1, 1, 1], 0.09)
        ctx.lineWidth = 1
        for (const q of [0.55, 0.68, 0.81]) {
          ctx.beginPath()
          ctx.arc(x, y, r * q, 0, Math.PI * 2)
          ctx.stroke()
        }
        ctx.fillStyle = css(hue)
        ctx.beginPath()
        ctx.arc(x, y, r * 0.36, 0, Math.PI * 2)
        ctx.fill()
      }
      ctx.strokeStyle = css(hue)
      ctx.lineWidth = Math.max(1.5, Math.min(3, r / 10))
      ctx.beginPath()
      ctx.arc(x, y, r, 0, Math.PI * 2)
      ctx.stroke()
    }
    ctx.globalAlpha = 1
  }
}
