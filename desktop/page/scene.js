// The start screen: a record made of sound. The bass sits in the middle, the highs at the edge;
// every kick runs through the grooves from the inside out. Drawn while the program starts, so it
// never makes the start longer. Without motion (a setting of the computer) it is one still picture.
const BPM = 124
const BEAT = 60 / BPM
const canvas = document.getElementById('scene')
const ctx = canvas.getContext('2d')
const still = matchMedia('(prefers-reduced-motion: reduce)')
const light = matchMedia('(prefers-color-scheme: light)')
const COLOURS = { dark: ['#3d7bfd', '#22d3ee', '#45d6c4', '#ffb03a', '#ff6a3d', '#ff4f9a'], light: ['#1f5fe0', '#0891b2', '#00897b', '#d97706', '#dc4a1f', '#d6286f'] }
let rings = 46
let arcs = 30
const PER_ARC = 10
const MARK = [[7.5, 12, 16], [11, 8.5, 19.5], [14.5, 10.5, 17.5], [18, 7, 21], [21.5, 12.5, 15.5]]

const mix = (a, b, t) => a + (b - a) * t
const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16))
function colour(stops, t) {
  const x = Math.min(0.9999, Math.max(0, t)) * (stops.length - 1)
  const i = Math.floor(x)
  return stops[i].map((v, k) => Math.round(mix(v, stops[i + 1][k], x - i))).join(',')
}
const palette = { dark: COLOURS.dark.map(rgb), light: COLOURS.light.map(rgb) }

/** The kick: there at once, gone before the next one. The first of a bar is stronger. */
function kick(t) {
  if (t < 0) return 0
  const n = Math.floor(t / BEAT)
  const x = t / BEAT - n
  return Math.min(1, x * 14) * Math.exp(-x * 4.2) * (n % 4 ? 0.78 : 1)
}
/** How high the groove stands at an angle: r is 0 in the middle, 1 at the edge. */
function groove(r, a, t) {
  const slow = Math.sin(a * 3 + t * 0.7) * Math.sin(a * 2 - t * 0.5 + r * 5)
  const melody = Math.sin(a * 7 - t * 1.7 + r * 9) * Math.sin(a * 5 + t * 1.1)
  const hats = Math.sin(a * 31 + r * 40) * Math.sin(a * 17 - t * 3)
  const wave = kick(t - r * 0.42)
  const off = kick(t - BEAT / 2 - r * 0.1)
  return (
    wave * (0.5 + 0.5 * Math.abs(slow)) * (1 - r * 0.45) +
    Math.max(0, melody) * 0.55 * Math.sin(Math.PI * r) +
    Math.abs(hats) * off * 0.5 * r * r
  )
}

const sparks = []
let lastBeat = -1
function throwSparks(t) {
  const n = Math.floor((t - 0.42) / BEAT)
  if (n === lastBeat || t < 0.9) return
  lastBeat = n
  for (let i = 0; i < (n % 4 ? 14 : 34); i++)
    sparks.push({ a: Math.random() * Math.PI * 2, born: t, out: 0.25 + Math.random() * 0.75, up: 0.3 + Math.random() * 0.9, life: 0.8 + Math.random() * 1.1, c: Math.random() })
  while (sparks.length > 160) sparks.shift()
}

function draw(t) {
  const dpr = Math.min(devicePixelRatio || 1, 1.75)
  const [w, h] = [canvas.clientWidth, canvas.clientHeight]
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
    canvas.width = Math.round(w * dpr)
    canvas.height = Math.round(h * dpr)
  }
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.clearRect(0, 0, w, h)
  const dark = !light.matches
  const stops = palette[dark ? 'dark' : 'light']
  ctx.globalCompositeOperation = dark ? 'lighter' : 'source-over'
  ctx.lineCap = 'round'

  const size = Math.min(w * 0.4, h * 0.5)
  const tilt = 1.02 + Math.sin(t * 0.35) * 0.09
  const [flat, high] = [Math.cos(tilt), Math.sin(tilt)]
  const lean = Math.sin(t * 0.27) * 0.1
  const [cl, sl] = [Math.cos(lean), Math.sin(lean)]
  const [cx, cy] = [w / 2, h * 0.47]
  const place = (r, a, up) => {
    const [x, y] = [Math.cos(a) * r, Math.sin(a) * r]
    const near = 1 / (1 - y * high * 0.28) // what is in front is larger
    const [px, py] = [x * near * size, (y * flat - up * high * 0.42) * near * size]
    return [cx + px * cl - py * sl, cy + px * sl + py * cl]
  }

  const turn = t * 0.55
  for (let i = 0; i < rings; i++) {
    const r = i / (rings - 1)
    // The record grows from the middle when it appears.
    const there = Math.min(1, Math.max(0, (t + 0.35) * 2.6 - r * 1.7))
    if (!there) continue
    const radius = mix(0.2, 1, r)
    const c = colour(stops, r)
    for (let k = 0; k < arcs; k++) {
      let top = 0
      ctx.beginPath()
      for (let j = 0; j <= PER_ARC; j++) {
        const a = ((k + j / PER_ARC) / arcs) * Math.PI * 2
        const up = groove(r, a + turn, t) * there
        top = Math.max(top, up)
        const [x, y] = place(radius, a, up * 0.62)
        if (j) ctx.lineTo(x, y)
        else ctx.moveTo(x, y)
      }
      ctx.strokeStyle = `rgba(${c},${Math.min(1, (dark ? 0.16 : 0.24) + top * 0.95) * there})`
      ctx.lineWidth = 0.8 + top * 1.7
      ctx.stroke()
    }
  }

  throwSparks(t)
  for (const s of sparks) {
    const age = (t - s.born) / s.life
    if (age >= 1) continue
    const [x, y] = place(1 + s.out * age, s.a + turn * 0.2, s.up * Math.sin(age * Math.PI * 0.8))
    ctx.fillStyle = `rgba(${colour(stops, 0.45 + s.c * 0.55)},${(1 - age) ** 1.5})`
    ctx.beginPath()
    ctx.arc(x, y, 1.2 + (1 - age) * 1.8, 0, Math.PI * 2)
    ctx.fill()
  }

  // The mark in the middle moves with the kick.
  ctx.globalCompositeOperation = 'source-over'
  const [mx, my] = place(0, 0, 0.16 + kick(t) * 0.1)
  const m = size * 0.0105 * (1 + kick(t) * 0.12)
  ctx.save()
  ctx.translate(mx, my)
  ctx.scale(m, m)
  ctx.translate(-14, -14)
  ctx.fillStyle = dark ? '#eceeee' : '#15181a'
  ctx.beginPath()
  ctx.roundRect(0, 0, 28, 28, 7)
  ctx.fill()
  ctx.strokeStyle = dark ? '#121314' : '#f4f5f5'
  ctx.lineWidth = 2
  ctx.beginPath()
  // The five bars of the logo: [x, top, bottom].
  for (const [i, [x, a, b]] of MARK.entries()) {
    const [mid, half] = [(a + b) / 2, ((b - a) / 2) * (0.8 + 0.35 * kick(t - i * 0.035))]
    ctx.moveTo(x, mid - half)
    ctx.lineTo(x, mid + half)
  }
  ctx.stroke()
  ctx.restore()
}

let begun = 0
let before = 0
let slow = 0
function frame(now) {
  begun ||= now
  // A computer that can't keep up gets fewer grooves, not a stutter.
  const gap = now - before
  if (before && gap < 200) slow = Math.max(0, slow + (gap > 30 ? 1 : -0.5))
  if (slow > 15 && rings > 22) {
    rings -= 8
    slow = 0
  }
  before = now
  if (canvas.offsetParent) draw((now - begun) / 1000)
  if (!still.matches) requestAnimationFrame(frame)
}
if (still.matches) {
  draw(2.2)
  addEventListener('resize', () => draw(2.2))
} else requestAnimationFrame(frame)
