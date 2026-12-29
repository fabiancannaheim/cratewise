// Colours of the theme for what is drawn instead of written.
import type { Rgb } from './gl'

let probe: CanvasRenderingContext2D | null = null
const seen = new Map<string, Rgb>()
/** Any CSS colour as three numbers, 0-1. */
export function paint(color: string): Rgb {
  const name = color.match(/^var\((--[\w-]+)\)$/)?.[1]
  const text = name ? getComputedStyle(document.documentElement).getPropertyValue(name).trim() : color
  const old = seen.get(text)
  if (old) return old
  if (!probe) {
    const c = document.createElement('canvas')
    c.width = c.height = 1
    probe = c.getContext('2d', { willReadFrequently: true })!
  }
  probe.fillStyle = text
  probe.fillRect(0, 0, 1, 1)
  const [r, g, b] = probe.getImageData(0, 0, 1, 1).data
  const out: Rgb = [r / 255, g / 255, b / 255]
  seen.set(text, out)
  return out
}
export const ink = (c: Rgb, a = 1) => `rgb(${c.map((v) => Math.round(v * 255)).join(' ')} / ${a})`
/** After a change of the theme. */
export const forget = () => seen.clear()
