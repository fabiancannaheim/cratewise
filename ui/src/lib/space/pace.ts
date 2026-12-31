// How a picture in 3D gets along with the computer: first fewer points, then it only moves when
// touched, then a flat picture. Some computers name a graphics chip and still take a second per
// picture, so the first ones are timed.
import { always } from './gl'

/** Found out once, for every picture until the page is loaded again. */
export const slow = { yes: false }

export class Pace {
  coarse = false
  tired = false
  #late = 0
  #timed: number[] = []

  /** Time since the picture before; true: too slow for 3D. */
  tick(ms: number): boolean {
    this.#late = ms > 80 ? this.#late + (ms > 300 ? 4 : 1) : Math.max(0, this.#late - 1)
    if (this.#late < 12) return false
    this.#late = 0
    if (this.tired) return this.#stop()
    if (this.coarse || devicePixelRatio <= 1) this.tired = true
    this.coarse = true
    return false
  }
  get timing(): boolean {
    return this.#timed.length < 5 && !always()
  }
  /** How long one of the first pictures took; true: too slow for 3D. */
  took(ms: number): boolean {
    this.#timed.push(ms)
    if (this.#timed.length === 1) return false // this one also had to get everything ready
    if (ms > 400) return this.#stop()
    if (this.#timed.length < 5) return false
    const usual = Math.min(...this.#timed.slice(1))
    if (usual > 80) return this.#stop()
    if (usual > 30) this.coarse = true
    return false
  }
  #stop(): boolean {
    if (always()) return false
    return (slow.yes = true)
  }
}
