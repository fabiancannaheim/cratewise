<script lang="ts">
  // One song as a land to look over and fly through (D-104): time from left to right, bass in front,
  // highs at the back, loudness upwards. A light goes along with what plays. A click plays from there.
  import { prefersReducedMotion } from 'svelte/motion'
  import { nearest, PARTS, css, type Beats } from '../../lib/cues.svelte'
  import { duration, note } from '../../lib/format'
  import { place, project, type Camera } from '../../lib/space/camera'
  import { NX, NY, type Rgb } from '../../lib/space/gl'
  import { ink, paint } from '../../lib/space/paint'
  import { hzAt, terrain, vOf, type Relief } from '../../lib/space/relief'
  import ChartTip from './ChartTip.svelte'
  import Ground, { type Look } from './Ground.svelte'

  let {
    relief,
    beats = null,
    title,
    span,
    playing,
    position,
    onplay,
  }: {
    relief: Relief
    beats?: Beats | null
    title: string
    /** How many seconds are in the picture. */
    span: number
    playing: boolean
    /** Where the song is now, in seconds; null if it isn't this one. */
    position: () => number | null
    onplay: (seconds: number) => void
  } = $props()

  let ground = $state() as ReturnType<typeof Ground>
  let hover = $state<[number, number] | null>(null)
  let at = $state(0) // the place in the song, for what is written and spoken
  const reduced = $derived(prefersReducedMotion.current)

  // ---- the piece of the song in the picture; zooming glides, and close up the view goes along
  const land = new Float32Array(NX * NY * 3)
  let from = $state.raw(0)
  let wide = $state.raw(0)
  let drawn = ''
  let sun = 0.3
  function step(dt: number) {
    const here = position()
    if (here !== null) at = here
    const goal = Math.min(span, relief.seconds)
    const old = wide || goal
    const next = old * (goal / old) ** (reduced ? 1 : 1 - Math.exp(-7 * dt))
    wide = Math.abs(Math.log(goal / next)) < 0.002 ? goal : next
    from = Math.max(0, Math.min(relief.seconds - wide, at - wide * 0.35))
    const key = `${from.toFixed(3)} ${wide.toFixed(3)}`
    if (key !== drawn) {
      drawn = key
      ground.setLand(terrain(relief, from, wide, land))
    }
    // The light stands where the song is, and the whole land lifts with the beat.
    const light = here === null ? 0.3 : Math.max(0, Math.min(1, uOf(at)))
    sun = reduced ? light : sun + (light - sun) * (1 - Math.exp(-5 * dt))
    return {
      moves: (playing && here !== null) || wide !== goal || Math.abs(sun - light) > 0.002,
      scene: { sun, lines: 36, sway: [here === null ? 0 : beat(at) * 0.07, 30, 1] as [number, number, number] },
    }
  }
  const uOf = (s: number) => (s - from) / wide
  const partAt = (s: number) => beats?.parts.find((p) => s * 1000 >= p.start_ms && s * 1000 < p.end_ms)
  /** How hard the beat hits right now, 0 to 1. */
  function beat(s: number): number {
    if (!beats?.sure || !playing || reduced) return 0
    const i = nearest(beats.beats, s * 1000)
    if (i < 0) return 0
    const last = beats.beats[i][0] <= s * 1000 ? beats.beats[i][0] : (beats.beats[i - 1]?.[0] ?? 0)
    return Math.exp(-Math.max(0, s - last / 1000) * 9)
  }
  $effect(() => {
    void relief
    drawn = ''
  })
  $effect(() => {
    void [hover, span, playing, beats, relief]
    ground.wake()
  })

  // ---- what stands on the land
  const NAMES: [number, string][] = [[45, 'Sub'], [130, 'Bass'], [700, 'Mids'], [5000, 'Highs']]
  const STEPS = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600]
  function mark(g: CanvasRenderingContext2D, c: Camera, look: Look) {
    const write = (text: string, x: number, y: number, color: Rgb, align: CanvasTextAlign) => {
      g.textAlign = align
      const tw = g.measureText(text).width
      const px = align === 'left' ? Math.min(x, c.w - tw - 4) : align === 'right' ? Math.max(x, tw + 4) : Math.max(tw / 2 + 4, Math.min(c.w - tw / 2 - 4, x))
      g.strokeStyle = ink(look.bg, 0.85)
      g.lineWidth = 4
      g.strokeText(text, px, y)
      g.fillStyle = ink(color)
      g.fillText(text, px, y)
    }
    // Along the edge that is nearer to the eye: the parts as a coloured line, and the time.
    const near = project(c, place(0.5, 0))[2] <= project(c, place(0.5, 1))[2] + 1e-6 ? -0.05 : 1.05
    const edge = (t: number, off = 0) => project(c, place(t, near + (near < 0 ? -off : off)))
    for (const p of beats && beats.parts.length > 1 ? beats.parts : []) {
      const [a, b] = [Math.max(0, uOf(p.start_ms / 1000)), Math.min(1, uOf(p.end_ms / 1000))]
      if (b <= a) continue
      const [l, r] = [edge(a), edge(b)]
      g.strokeStyle = ink(paint(css(PARTS[p.kind].color)))
      g.lineWidth = 3
      g.beginPath()
      g.moveTo(l[0] + 1, l[1])
      g.lineTo(r[0] - 1, r[1])
      g.stroke()
      const name = PARTS[p.kind].name
      if (Math.hypot(r[0] - l[0], r[1] - l[1]) > g.measureText(name).width + 12) write(name, (l[0] + r[0]) / 2, edge((a + b) / 2, 0.06)[1] + 4, look.text, 'center')
    }
    const every = STEPS.find((s) => (s / wide) * c.w > 90) ?? 1200
    for (let s = Math.ceil(from / every) * every; s <= from + wide + 0.001; s += every) {
      const q = edge(uOf(s), 0.15)
      write(duration(s), q[0], q[1] + 10, look.muted, 'center')
    }
    // Pitch, along the side that is nearer.
    const side = project(c, place(0, 0.5))[2] <= project(c, place(1, 0.5))[2] ? 0 : 1
    for (const [hz, name] of NAMES) {
      const q = project(c, place(side ? 1.075 : -0.075, vOf(relief, hz)))
      write(name, q[0], q[1], look.muted, side ? 'left' : 'right')
    }
    const u = uOf(at)
    const here = position() !== null
    if (hover) wire(g, c, hover[0], look.muted, 0.5)
    if (here && u >= -0.02 && u <= 1.02) wire(g, c, u, look.accent, 1)
    if (hover) {
      const q = project(c, place(hover[0], hover[1], ground.heightAt(...hover)))
      g.fillStyle = ink(look.text)
      g.beginPath()
      g.arc(q[0], q[1], 4, 0, 7)
      g.fill()
    }
  }
  /** A line over hills and valleys at one moment of the song. */
  function wire(g: CanvasRenderingContext2D, c: Camera, u: number, color: Rgb, strength: number) {
    const N = 90
    for (const [lw, a] of [[7, 0.16], [2, 0.95]]) {
      g.strokeStyle = ink(color, a * strength)
      g.lineWidth = lw
      g.beginPath()
      for (let i = 0; i <= N; i++) {
        const v = -0.04 + (1.08 * i) / N
        const q = project(c, place(u, v, ground.heightAt(u, v) + 0.008))
        if (i) g.lineTo(q[0], q[1])
        else g.moveTo(q[0], q[1])
      }
      g.stroke()
    }
  }

  function go(s: number) {
    at = Math.max(0, Math.min(relief.seconds - 0.5, s))
    onplay(at)
    ground.wake()
  }
  function keydown(e: KeyboardEvent) {
    if (e.ctrlKey || e.altKey || e.metaKey) return
    const far = e.shiftKey ? 30 : 5
    const to = { ArrowRight: at + far, ArrowUp: at + far, ArrowLeft: at - far, ArrowDown: at - far, PageUp: at + 60, PageDown: at - 60, Home: 0, End: relief.seconds - 10 }[e.key]
    if (to === undefined) return
    e.preventDefault()
    e.stopPropagation()
    go(to)
  }
  const said = (s: number) => {
    const p = partAt(s)
    return `${duration(s)}${p ? `, ${PARTS[p.kind].name}` : ''}`
  }
  const pitchText = (hz: number) => `${hz < 1000 ? `${Math.round(hz)} Hz` : `${(hz / 1000).toFixed(1)} kHz`}${hz < 2000 ? ` (${note(hz)})` : ''}`
</script>

<Ground
  bind:this={ground}
  {step}
  {mark}
  side={-0.16}
  onpoint={(uv) => (hover = uv)}
  onpress={(uv) => go(from + uv[0] * wide)}
  role="slider"
  tabindex={0}
  aria-label="Place in {title}"
  aria-valuemin={0}
  aria-valuemax={Math.round(relief.seconds)}
  aria-valuenow={Math.round(at)}
  aria-valuetext={said(at)}
  onkeydown={keydown}
>
  {#snippet tip(c, width)}
    {#if hover}
      {@const [x, y] = project(c, place(hover[0], hover[1], ground.heightAt(...hover)))}
      <ChartTip {x} y={Math.max(34, y - 20)} {width}><b>{said(from + hover[0] * wide)}</b> · {pitchText(hzAt(relief, hover[1]))}</ChartTip>
    {/if}
  {/snippet}
</Ground>
