// The eye that looks at the stage: turns around it, looks from the side or from above, and always
// stands so far away that all of it fits. Plain numbers, no library. The stage lies on the ground:
// u from left to right, v from front to back (both 0-1), and up.

export const WIDE = 2.7
export const DEEP = 1.55
export const HIGH = 0.76
/** The ground goes on a little beyond the first and the last step. */
export const PAD = 0.06

export type Eye = { yaw: number; pitch: number }
export type Camera = { m: Float32Array; eye: [number, number, number]; w: number; h: number }
type V3 = [number, number, number]

export const place = (u: number, v: number, up = 0): V3 => [(u - 0.5) * WIDE, up * HIGH, (0.5 - v) * DEEP]

const FOV = (30 * Math.PI) / 180
const F = 1 / Math.tan(FOV / 2)
const cross = (a: V3, b: V3): V3 => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
const dot = (a: V3, b: V3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2]

/** Closer to one place: how much, and how far the picture is moved (-1 to 1 is all of it). */
export type Zoom = { by: number; x: number; y: number }

/** `top`, `bottom`: what stays free above and below, in pixels. */
export function camera(e: Eye, w: number, h: number, top: number, bottom: number, zoom: Zoom = { by: 1, x: 0, y: 0 }): Camera {
  const [sy, cy, sp, cp] = [Math.sin(e.yaw), Math.cos(e.yaw), Math.sin(e.pitch), Math.cos(e.pitch)]
  const back: V3 = [sy * cp, sp, cy * cp] // from the stage to the eye
  const right: V3 = [cy, 0, -sy]
  const up = cross(back, right)
  const corners: V3[] = []
  for (const u of [-PAD, 1 + PAD]) for (const v of [-PAD, 1 + PAD]) for (const y of [0, 1]) corners.push(place(u, v, y))
  const aspect = w / h
  const room = (h - top - bottom) / h
  // The nearest distance at which every corner is in the picture.
  const span = (d: number): [number, number, number] => {
    let [x, lo, hi] = [0, Infinity, -Infinity]
    for (const c of corners) {
      const z = d - dot(c, back)
      if (z < 0.1) return [Infinity, 0, Infinity]
      x = Math.max(x, Math.abs((dot(c, right) * F) / aspect / z))
      const y = (dot(c, up) * F) / z
      lo = Math.min(lo, y)
      hi = Math.max(hi, y)
    }
    return [x, lo, hi]
  }
  let [near, far] = [0.5, 30]
  for (let i = 0; i < 22; i++) {
    const d = (near + far) / 2
    const [x, lo, hi] = span(d)
    if (x < 0.97 && hi - lo < 2 * room * 0.97) far = d
    else near = d
  }
  const [, lo, hi] = span(far)
  const middle = (bottom - top) / h // in the middle of the free part
  const shift = middle - (lo + hi) / 2
  const eye: V3 = [back[0] * far, back[1] * far, back[2] * far]
  const [n, f] = [far / 8, far * 4]
  const [a, b] = [(f + n) / (n - f), (2 * f * n) / (n - f)]
  // projection x view; `shift` moves the finished picture up or down
  const row = (r: V3, k: number) => [r[0] * k, r[1] * k, r[2] * k, -dot(r, eye) * k]
  const Z = row(back, 1)
  const X = row(right, F / aspect).map((v, i) => v * zoom.by - zoom.x * Z[i])
  const Y = row(up, F).map((v, i) => (v - shift * Z[i]) * zoom.by - zoom.y * Z[i])
  const m = new Float32Array(16)
  for (let i = 0; i < 4; i++) {
    m[i * 4] = X[i]
    m[i * 4 + 1] = Y[i]
    m[i * 4 + 2] = a * Z[i] + (i === 3 ? b : 0)
    m[i * 4 + 3] = -Z[i]
  }
  return { m, eye, w, h }
}

/** Where a point of the stage is on the screen: x, y in pixels and how far away. */
export function project(c: Camera, p: V3): [number, number, number] {
  const { m } = c
  const at = (r: number) => m[r] * p[0] + m[r + 4] * p[1] + m[r + 8] * p[2] + m[r + 12]
  const w = at(3)
  return [((at(0) / w + 1) / 2) * c.w, ((1 - at(1) / w) / 2) * c.h, w]
}

/** The place under a pixel: the first point of the land the eye meets, or the ground. */
export function pick(c: Camera, x: number, y: number, height: (u: number, v: number) => number): [number, number] {
  const { m, eye } = c
  // The direction whose projection is (x, y): two linear equations, solved by a cross product.
  const nx = (x / c.w) * 2 - 1
  const ny = 1 - (y / c.h) * 2
  const plane = (r: number, n: number): V3 => [m[r] - n * m[3], m[r + 4] - n * m[7], m[r + 8] - n * m[11]]
  let d = cross(plane(0, nx), plane(1, ny))
  if (m[3] * d[0] + m[7] * d[1] + m[11] * d[2] < 0) d = [-d[0], -d[1], -d[2]]
  const down = d[1] > -1e-6 ? -1e-6 : d[1] // looking past the horizon: far at the back
  const end = -eye[1] / down
  const start = Math.max(0, (HIGH * 1.2 - eye[1]) / down)
  const uv = (t: number): [number, number] => [(eye[0] + d[0] * t) / WIDE + 0.5, 0.5 - (eye[2] + d[2] * t) / DEEP]
  const STEPS = 160
  for (let i = 1; i <= STEPS; i++) {
    const t = start + ((end - start) * i) / STEPS
    const [u, v] = uv(t)
    if (eye[1] + d[1] * t <= height(u, v) * HIGH) return uv(t - (end - start) / STEPS / 2)
  }
  return uv(end)
}
