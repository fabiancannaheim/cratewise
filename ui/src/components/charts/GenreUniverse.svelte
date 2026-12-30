<script lang="ts" module>
  export type Star = {
    id: number
    genre: number // 0 = no genre
    energy: number | null // 0..1
    bpm: number | null
    key: string | null
    artist: string
    title: string
    mix: string
    duration: number | null
    art: boolean
    own?: boolean // its genre is my own word
  }
  export type Universe = { stars: Star[]; total: number; sampled: boolean }
  export type Pick = { kind: 'genre'; id: number | null } | { kind: 'star'; star: Star }
</script>

<script lang="ts">
  // The genre universe (Genres → Map): your tree as nested bubbles, every song a star in
  // its most specific genre. Zoom with a click (or the wheel / pinch), drag to pan; up
  // close, stars turn into their covers. Click a star to play it.
  //
  // Encoding: bubble area = songs in or below; colour = the genre family (top-level
  // genres, or the children of an umbrella genre that holds most of the library; fixed
  // per genre, so zooming never repaints; the umbrella itself is neutral "starlight");
  // star brightness and size = energy (one hue, sequential: more energy is more vivid). Names are drawn on the bubbles; the
  // navigator under the map and the table view carry the same information.
  import { hierarchy, pack, type HierarchyCircularNode } from 'd3-hierarchy'
  import { onMount } from 'svelte'
  import { familySlots, genreState, type GenreTree } from '../../lib/genres.svelte'
  import { player } from '../../lib/player.svelte'
  import { ui } from '../../lib/ui.svelte'

  let {
    tree,
    universe,
    focus = null,
    focusPath = [],
    picked = null,
    mine = false,
    onfocus,
    onpick,
    onplay,
  }: {
    tree: GenreTree
    universe: Universe | null
    focus?: number | null // genre id the view is zoomed into (null: whole library)
    focusPath?: number[] // the genres above it the way the user came (a genre can have two parents)
    picked?: number | null // highlighted star id
    mine?: boolean // only my own word shines, the borrowed ones are pale
    onfocus: (id: number | null, path: number[]) => void
    onpick?: (p: Pick | null) => void
    onplay?: (s: Star, siblings: Star[]) => void
  } = $props()

  type Datum =
    | { kind: 'root' }
    | { kind: 'genre'; id: number; name: string; tracks: number; direct: number; slot: number; extra: number }
    | { kind: 'none'; tracks: number; slot: number }
    | { kind: 'star'; star: Star; slot: number }
  type N = HierarchyCircularNode<Datum>

  const NONE = 0
  const MAX_DEPTH = 8

  // ------------------------------------------------------------------ layout

  const layout = $derived.by(() => {
    const byId = tree === genreState.tree ? genreState.byId : new Map(tree.nodes.map((n) => [n.id, n]))
    const starsOf = new Map<number, Star[]>()
    for (const s of universe?.stars ?? []) {
      const l = starsOf.get(s.genre)
      if (l) l.push(s)
      else starsOf.set(s.genre, [s])
    }
    const ratio = universe && universe.sampled ? universe.stars.length / Math.max(1, universe.total) : 1
    const roots = tree.nodes.filter((n) => !n.parents.length && n.tracks > 0)
    // The world's map keeps the colours of mine.
    const fam = familySlots(genreState.tree ?? tree, genreState.byId)
    // -1 (umbrella) is drawn as neutral starlight: palette index 9
    const slotFor = (id: number, inherited: number) => {
      const s = fam.get(id)
      return s === undefined ? inherited : s < 0 ? 9 : s
    }

    function genre(id: number, slot: number, depth: number, seen: Set<number>): Datum & { children?: unknown[] } {
      const g = byId.get(id)!
      const kids =
        depth < MAX_DEPTH
          ? g.children
              .map((c) => byId.get(c))
              .filter((c) => c && c.tracks > 0 && !seen.has(c.id))
              .map((c) => genre(c!.id, slotFor(c!.id, slot), depth + 1, new Set([...seen, c!.id])))
          : []
      const stars = (starsOf.get(id) ?? []).map((s) => ({ kind: 'star' as const, star: s, slot }))
      // A genre whose songs weren't sampled still gets its size.
      const extra = !kids.length && !stars.length ? Math.max(1, Math.round(g.tracks * ratio)) : 0
      return { kind: 'genre', id, name: g.name, tracks: g.tracks, direct: g.direct, slot, extra, children: [...kids, ...stars] }
    }

    const top: unknown[] = roots.map((r) => genre(r.id, slotFor(r.id, 8), 1, new Set([r.id])))
    const loose = starsOf.get(NONE) ?? []
    if (tree.no_genre > 0) {
      top.push({
        kind: 'none',
        tracks: tree.no_genre,
        slot: 8,
        children: loose.map((s) => ({ kind: 'star', star: s, slot: 8 })),
      })
    }
    const h = hierarchy<Datum>({ kind: 'root', children: top } as Datum, (d) => (d as { children?: Datum[] }).children)
      .sum((d) => (d.kind === 'star' ? 1 : d.kind === 'genre' ? d.extra : 0))
      .sort((a, b) => {
        // genres first, biggest first; stars calm → energetic so bright ones cluster
        const ak = a.data.kind === 'star' ? 1 : 0
        const bk = b.data.kind === 'star' ? 1 : 0
        if (ak !== bk) return ak - bk
        if (a.data.kind === 'star' && b.data.kind === 'star') return (a.data.star.energy ?? 0) - (b.data.star.energy ?? 0)
        return (b.value ?? 0) - (a.value ?? 0)
      })
    const root = pack<Datum>()
      .size([1000, 1000])
      .padding((n) => (n.depth === 0 ? 18 : n.children?.some((c) => c.data.kind !== 'star') ? 6 : 2.5))(h)
    const nodes = root.descendants()
    return { root, nodes }
  })

  // ------------------------------------------------------------------ colours

  type Palette = { series: [number, number, number][]; bg: string; text: string; muted: string; surface: [number, number, number]; sky: string[]; light: boolean }
  let pal = $state<Palette | null>(null)

  function hex(css: string): [number, number, number] {
    const h = css.trim().replace('#', '')
    const v = h.length === 3 ? h.split('').map((c) => c + c).join('') : h
    return [parseInt(v.slice(0, 2), 16), parseInt(v.slice(2, 4), 16), parseInt(v.slice(4, 6), 16)]
  }

  function readPalette() {
    const s = getComputedStyle(document.documentElement)
    const v = (n: string) => s.getPropertyValue(n)
    pal = {
      series: [
        ...Array.from({ length: 8 }, (_, i) => hex(v(`--series-${i + 1}`))),
        hex(v('--series-other')),
        hex(v('--starlight')), // the umbrella genre
      ],
      bg: v('--bg').trim(),
      text: v('--text').trim(),
      muted: v('--muted').trim(),
      surface: hex(v('--surface')),
      sky: ['--sky-1', '--sky-2', '--sky-3'].map((n) => v(n).trim()),
      light: ui.light,
    }
    dirty = true
  }

  const mix = (a: [number, number, number], b: [number, number, number], t: number): [number, number, number] => [
    a[0] + (b[0] - a[0]) * t,
    a[1] + (b[1] - a[1]) * t,
    a[2] + (b[2] - a[2]) * t,
  ]
  const css = (c: [number, number, number], a = 1) => `rgba(${c[0] | 0},${c[1] | 0},${c[2] | 0},${a})`
  const WHITE: [number, number, number] = [255, 255, 255]
  const BLACK: [number, number, number] = [0, 0, 0]

  // ------------------------------------------------------------------ view

  let canvas: HTMLCanvasElement | undefined = $state()
  let box: HTMLDivElement | undefined = $state()
  let W = $state(600)
  let H = $state(600)
  let view = { x: 500, y: 500, k: 0.6 } // world point at the centre, pixels per unit
  let anim: { from: typeof view; to: typeof view; t0: number; ms: number } | null = null
  let dirty = true
  let raf = 0

  const fitK = () => Math.min(W, H) / 1000 / 1.04

  function viewFor(n: N | null) {
    if (!n || n.depth === 0) return { x: 500, y: 500, k: fitK() }
    return { x: n.x, y: n.y, k: Math.min(W, H) / (2 * n.r * 1.06) }
  }

  function flyTo(to: typeof view, ms = 750) {
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) ms = 0
    anim = { from: { ...view }, to, t0: performance.now(), ms }
    dirty = true
  }

  const ease = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2)

  function step(now: number) {
    if (anim) {
      const t = anim.ms ? Math.min(1, (now - anim.t0) / anim.ms) : 1
      const e = ease(t)
      const lk = Math.log(anim.from.k) + (Math.log(anim.to.k) - Math.log(anim.from.k)) * e
      // move in screen-sized steps: zooming out first feels like flying
      view = {
        k: Math.exp(lk),
        x: anim.from.x + (anim.to.x - anim.from.x) * e,
        y: anim.from.y + (anim.to.y - anim.from.y) * e,
      }
      if (t >= 1) anim = null
      dirty = true
    }
    const pulsing = player.track && starOnScreen(player.track.id)
    if (dirty || pulsing) {
      draw(now)
      dirty = false
    }
    raf = requestAnimationFrame(step)
  }

  const sx = (x: number) => (x - view.x) * view.k + W / 2
  const sy = (y: number) => (y - view.y) * view.k + H / 2
  const wx = (px: number) => (px - W / 2) / view.k + view.x
  const wy = (py: number) => (py - H / 2) / view.k + view.y

  function starOnScreen(id: number): boolean {
    const n = starNode.get(id)
    if (!n) return false
    const r = n.r * view.k
    return r > 1 && sx(n.x) > -r && sx(n.x) < W + r && sy(n.y) > -r && sy(n.y) < H + r
  }

  const starNode = $derived(new Map(layout.nodes.filter((n) => n.data.kind === 'star').map((n) => [(n.data as { star: Star }).star.id, n])))
  const idOf = (n: N): number | null => (n.data.kind === 'genre' ? n.data.id : n.data.kind === 'none' ? NONE : null)
  const pathTo = (n: N): number[] => n.ancestors().reverse().slice(1).map((a) => idOf(a) ?? -1)
  const focusNode = $derived.by(() => {
    if (focus === null) return layout.root
    const all = layout.nodes.filter((n) => n.data.kind !== 'star' && idOf(n) === focus)
    const want = focusPath.join(',')
    return all.find((n) => pathTo(n).join(',') === want) ?? all[0] ?? layout.root
  })

  // ------------------------------------------------------------------ covers

  const covers = new Map<number, HTMLImageElement | 'loading' | 'none'>()
  let loadingCovers = 0

  function cover(s: Star): HTMLImageElement | null {
    if (!s.art) return null
    const c = covers.get(s.id)
    if (c instanceof HTMLImageElement) return c
    if (c === undefined && loadingCovers < 12) {
      covers.set(s.id, 'loading')
      loadingCovers++
      const img = new Image()
      img.decoding = 'async'
      img.onload = () => {
        covers.set(s.id, img)
        loadingCovers--
        dirty = true
      }
      img.onerror = () => {
        covers.set(s.id, 'none')
        loadingCovers--
      }
      img.src = `/api/tracks/${s.id}/artwork?size=128`
    }
    return null
  }

  // ------------------------------------------------------------------ drawing

  const FONT = getComputedStyle(document.documentElement).getPropertyValue('--font') || 'system-ui, sans-serif'

  function fit(ctx: CanvasRenderingContext2D, text: string, max: number): string {
    if (ctx.measureText(text).width <= max) return text
    let lo = 0
    let hi = text.length
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1
      if (ctx.measureText(text.slice(0, mid) + '…').width <= max) lo = mid
      else hi = mid - 1
    }
    return lo >= 3 ? text.slice(0, lo).trimEnd() + '…' : ''
  }

  function pill(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number) {
    const r = h / 2
    ctx.beginPath()
    ctx.moveTo(x - w / 2 + r, y - h / 2)
    ctx.arcTo(x + w / 2, y - h / 2, x + w / 2, y + h / 2, r)
    ctx.arcTo(x + w / 2, y + h / 2, x - w / 2, y + h / 2, r)
    ctx.arcTo(x - w / 2, y + h / 2, x - w / 2, y - h / 2, r)
    ctx.arcTo(x - w / 2, y - h / 2, x + w / 2, y - h / 2, r)
    ctx.closePath()
  }

  function genreName(d: Datum): string {
    return d.kind === 'genre' ? d.name : d.kind === 'none' ? 'No genre' : ''
  }

  function draw(now: number) {
    const ctx = canvas?.getContext('2d')
    if (!ctx || !pal) return
    const dpr = window.devicePixelRatio || 1
    if (canvas!.width !== Math.round(W * dpr) || canvas!.height !== Math.round(H * dpr)) {
      canvas!.width = Math.round(W * dpr)
      canvas!.height = Math.round(H * dpr)
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    const light = pal.light

    // night sky / paper
    const bg = ctx.createRadialGradient(W / 2, H * 0.42, 0, W / 2, H / 2, Math.max(W, H) * 0.75)
    pal.sky.forEach((c, i) => bg.addColorStop(i / 2, c))
    ctx.fillStyle = bg
    ctx.fillRect(0, 0, W, H)
    if (!light) drawDust(ctx)

    const k = view.k
    const labels: (() => void)[] = []
    const fDepth = focusNode.depth
    const hoverKey = hover

    for (const n of layout.nodes) {
      if (n.depth === 0) continue
      const r = n.r * k
      const x = sx(n.x)
      const y = sy(n.y)
      if (x + r < 0 || x - r > W || y + r < 0 || y - r > H || r < 0.35) continue
      const d = n.data
      const base = pal.series[d.kind === 'root' ? 8 : d.slot] ?? pal.series[8]

      if (d.kind === 'star') {
        const s = d.star
        const e = s.energy ?? 0.4
        // sequential: calm = soft and small, energetic = vivid and big (towards white at
        // night, deep by day). Close up every song gets the full size for its cover.
        const vivid = light ? mix(mix(base, WHITE, 0.6), mix(base, BLACK, 0.25), e) : mix(mix(base, pal.surface, 0.55), mix(base, WHITE, 0.7), e)
        const pale = mine && !s.own
        const c = pale ? mix(pal.series[8], light ? WHITE : pal.surface, 0.62) : vivid
        const close = r > 13
        const rr = Math.max(0.6, r * (close ? 0.88 : 0.42 + 0.46 * e))
        const j = close ? 0 : r * 0.32
        const xs = x + j * jitter(s.id, 1)
        const ys = y + j * jitter(s.id, 2)
        const img = close ? cover(s) : null
        if (close && !img) {
          vinyl(ctx, xs, ys, rr, base, c)
        } else if (img) {
          ctx.save()
          ctx.beginPath()
          ctx.arc(x, y, rr, 0, Math.PI * 2)
          ctx.clip()
          ctx.drawImage(img, x - rr, y - rr, rr * 2, rr * 2)
          ctx.restore()
          ctx.lineWidth = Math.min(3, rr / 10)
          ctx.strokeStyle = css(c, 0.95)
          ctx.beginPath()
          ctx.arc(x, y, rr, 0, Math.PI * 2)
          ctx.stroke()
        } else {
          if (!light && !pale && rr > 1 && (e > 0.45 || mine)) {
            const glow = ctx.createRadialGradient(xs, ys, 0, xs, ys, rr * 3)
            glow.addColorStop(0, css(c, mine ? 0.5 : 0.35 * e))
            glow.addColorStop(1, css(c, 0))
            ctx.globalCompositeOperation = 'lighter'
            ctx.fillStyle = glow
            ctx.fillRect(xs - rr * 3, ys - rr * 3, rr * 6, rr * 6)
            ctx.globalCompositeOperation = 'source-over'
          }
          ctx.fillStyle = css(c, 1)
          ctx.beginPath()
          ctx.arc(xs, ys, rr, 0, Math.PI * 2)
          ctx.fill()
        }
        const isPlaying = player.track?.id === s.id
        if (isPlaying || picked === s.id || hoverKey === n) {
          const pulse = isPlaying && player.playing ? 0.5 + 0.5 * Math.sin(now / 180) : 0
          ctx.lineWidth = 2
          ctx.strokeStyle = css(light ? BLACK : WHITE, 0.9)
          ctx.beginPath()
          ctx.arc(xs, ys, Math.max(rr, 3) + 3 + pulse * 4, 0, Math.PI * 2)
          ctx.stroke()
        }
        if (rr > 30) {
          labels.push(() => starLabel(ctx, s, xs, ys, rr))
        }
        continue
      }

      // genre / no-genre bubble: a glassy orb
      const deep = n.depth - 1
      const g = ctx.createRadialGradient(x - r * 0.3, y - r * 0.35, r * 0.05, x, y, r)
      if (light) {
        g.addColorStop(0, css(mix(base, WHITE, 0.92), 0.85))
        g.addColorStop(1, css(mix(base, WHITE, 0.7 - deep * 0.08), 0.9))
      } else {
        g.addColorStop(0, css(base, 0.05 + deep * 0.02))
        g.addColorStop(0.85, css(base, 0.13 + deep * 0.03))
        g.addColorStop(1, css(base, 0.26))
      }
      ctx.fillStyle = g
      ctx.beginPath()
      ctx.arc(x, y, r, 0, Math.PI * 2)
      ctx.fill()
      const hot = hoverKey === n || (d.kind === 'genre' && d.id === focus)
      ctx.lineWidth = hot ? 2.5 : n.depth === 1 ? 1.6 : 1
      ctx.strokeStyle = light ? css(mix(base, BLACK, 0.3), hot ? 1 : 0.75) : css(mix(base, WHITE, hot ? 0.45 : 0.15), hot ? 1 : 0.7)
      if (d.kind === 'none') ctx.setLineDash([4, 4])
      ctx.stroke()
      ctx.setLineDash([])

      // names: the focus's children and grandchildren, when there's room
      const rel = n.depth - fDepth
      if (rel >= 1 && rel <= 2 && r > 26) {
        const labelledKids = n.children?.some((c) => c.data.kind !== 'star' && c.r * k > 26 && rel === 1)
        labels.push(() => genreLabel(ctx, n, x, y, r, !!labelledKids, rel))
      }
    }
    for (const l of labels) l()

    if (!universe) {
      ctx.fillStyle = pal.muted
      ctx.font = `500 13px ${FONT}`
      ctx.textAlign = 'center'
      ctx.fillText('Gathering your songs…', W / 2, H - 18)
    }
  }

  /** -1..1, fixed per song: a little life in the star field. */
  function jitter(id: number, k: number): number {
    const v = Math.sin(id * (12.9898 + k * 4.1414)) * 43758.5453
    return (v - Math.floor(v)) * 2 - 1
  }

  /** A song without a cover, up close: a small record with a label in its colour. */
  function vinyl(ctx: CanvasRenderingContext2D, x: number, y: number, r: number, base: [number, number, number], c: [number, number, number]) {
    const g = ctx.createRadialGradient(x - r * 0.3, y - r * 0.3, r * 0.1, x, y, r)
    g.addColorStop(0, css([48, 52, 55]))
    g.addColorStop(1, css([13, 14, 15]))
    ctx.fillStyle = g
    ctx.beginPath()
    ctx.arc(x, y, r, 0, Math.PI * 2)
    ctx.fill()
    ctx.strokeStyle = css(WHITE, 0.07)
    ctx.lineWidth = 1
    for (let q = 0.5; q < 0.95; q += 0.09) {
      ctx.beginPath()
      ctx.arc(x, y, r * q, 0, Math.PI * 2)
      ctx.stroke()
    }
    ctx.fillStyle = css(mix(base, c, 0.5), 1)
    ctx.beginPath()
    ctx.arc(x, y, r * 0.36, 0, Math.PI * 2)
    ctx.fill()
    ctx.fillStyle = css([13, 14, 15])
    ctx.beginPath()
    ctx.arc(x, y, Math.max(1, r * 0.04), 0, Math.PI * 2)
    ctx.fill()
  }

  /** The name on as many as two lines, each shortened with "…" if needed. */
  function wrap(ctx: CanvasRenderingContext2D, text: string, max: number): string[] {
    if (ctx.measureText(text).width <= max) return [text]
    const words = text.split(' ')
    if (words.length > 1) {
      let line = words[0]
      let i = 1
      while (i < words.length && ctx.measureText(line + ' ' + words[i]).width <= max) line += ' ' + words[i++]
      const rest = fit(ctx, words.slice(i).join(' '), max)
      if (ctx.measureText(line).width <= max && rest) return [line, rest]
    }
    const one = fit(ctx, text, max)
    return one ? [one] : []
  }

  function genreLabel(ctx: CanvasRenderingContext2D, n: N, x: number, y: number, r: number, atTop: boolean, rel: number) {
    if (!pal) return
    const fs = Math.max(11, Math.min(rel === 1 ? 22 : 15, r / 4.2))
    ctx.font = `650 ${fs}px ${FONT}`
    const lines = wrap(ctx, genreName(n.data), (atTop ? 1.1 : 1.5) * r)
    if (!lines.length) return
    const count = (n.data.kind === 'genre' || n.data.kind === 'none' ? n.data.tracks : 0).toLocaleString()
    const showCount = !atTop && r > 54
    const lh = fs * 1.2
    const extra = (lines.length - 1) * lh
    const ty = atTop ? Math.max(fs * 1.4, y - r - extra / 2) : y - (showCount ? fs * 0.35 : 0) - extra / 2
    const w = Math.max(...lines.map((l) => ctx.measureText(l).width)) + fs * 1.1
    pill(ctx, x, ty + extra / 2, w, fs * 1.6 + extra)
    ctx.fillStyle = css(pal.light ? WHITE : BLACK, pal.light ? 0.86 : 0.62)
    ctx.fill()
    ctx.fillStyle = pal.text
    ctx.textAlign = 'center'
    ctx.textBaseline = 'middle'
    lines.forEach((l, i) => ctx.fillText(l, x, ty + 0.5 + i * lh))
    if (showCount) {
      const cs = Math.max(10.5, fs * 0.62)
      ctx.font = `500 ${cs}px ${FONT}`
      const t = `${count} song${count === '1' ? '' : 's'}`
      const cw = ctx.measureText(t).width + cs
      const cy = ty + extra + fs * 1.45
      pill(ctx, x, cy, cw, cs * 1.5)
      ctx.fillStyle = css(pal.light ? WHITE : BLACK, pal.light ? 0.8 : 0.55)
      ctx.fill()
      ctx.fillStyle = pal.muted
      ctx.fillText(t, x, cy + 0.5)
    }
  }

  function starLabel(ctx: CanvasRenderingContext2D, s: Star, x: number, y: number, r: number) {
    if (!pal) return
    const fs = Math.max(10.5, Math.min(14, r / 4.5))
    ctx.font = `650 ${fs}px ${FONT}`
    const title = fit(ctx, s.title, r * 1.5)
    ctx.font = `500 ${fs * 0.9}px ${FONT}`
    const artist = fit(ctx, s.artist, r * 1.5)
    const ty = y + r * 0.42
    const g = ctx.createLinearGradient(0, y, 0, y + r)
    g.addColorStop(0, css(BLACK, 0))
    g.addColorStop(0.45, css(BLACK, 0.62))
    ctx.save()
    ctx.beginPath()
    ctx.arc(x, y, r - 1, 0, Math.PI * 2)
    ctx.clip()
    ctx.fillStyle = g
    ctx.fillRect(x - r, y, r * 2, r)
    ctx.restore()
    ctx.textAlign = 'center'
    ctx.textBaseline = 'middle'
    ctx.fillStyle = css(WHITE)
    ctx.font = `650 ${fs}px ${FONT}`
    if (title) ctx.fillText(title, x, ty)
    ctx.fillStyle = css(WHITE, 0.8)
    ctx.font = `500 ${fs * 0.9}px ${FONT}`
    if (artist && r > 44) ctx.fillText(artist, x, ty + fs * 1.25)
  }

  // A few hundred faint, fixed specks: the night sky drifts a little with the view.
  const dust = Array.from({ length: 220 }, (_, i) => {
    const a = Math.sin(i * 12.9898) * 43758.5453
    const b = Math.sin(i * 78.233) * 12345.6789
    return { x: a - Math.floor(a), y: b - Math.floor(b), s: ((i * 37) % 10) / 10 }
  })
  function drawDust(ctx: CanvasRenderingContext2D) {
    const ox = (view.x / 1000) * 30
    const oy = (view.y / 1000) * 30
    for (const p of dust) {
      ctx.fillStyle = css(WHITE, 0.05 + p.s * 0.12)
      const x = (((p.x * (W + 60) - ox) % (W + 60)) + W + 60) % (W + 60)
      const y = (((p.y * (H + 60) - oy) % (H + 60)) + H + 60) % (H + 60)
      ctx.fillRect(x - 30, y - 30, p.s > 0.8 ? 1.6 : 1, p.s > 0.8 ? 1.6 : 1)
    }
  }

  // ------------------------------------------------------------------ pointer

  let hover = $state<N | null>(null)
  let grabbing = $state(false)
  let tip = $state<{ x: number; y: number } | null>(null)
  let drag: { x: number; y: number; vx: number; vy: number; moved: boolean; id: number } | null = null
  const pointers = new Map<number, { x: number; y: number }>()
  let pinch: { d: number; k: number } | null = null

  /** The deepest node under a screen point; tiny stars count as their genre. */
  function hit(px: number, py: number): N | null {
    const x = wx(px)
    const y = wy(py)
    let n: N = layout.root
    for (;;) {
      const next: N | undefined = n.children?.find((c) => {
        const dx = c.x - x
        const dy = c.y - y
        const pad = c.data.kind === 'star' ? Math.max(c.r, 4 / view.k) : c.r
        return dx * dx + dy * dy <= pad * pad
      })
      if (!next) break
      if (next.data.kind === 'star' && next.r * view.k < 2.2) break
      n = next
    }
    return n.depth === 0 ? null : n
  }

  function local(e: PointerEvent | WheelEvent) {
    const b = canvas!.getBoundingClientRect()
    return { x: e.clientX - b.left, y: e.clientY - b.top }
  }

  function down(e: PointerEvent) {
    canvas!.setPointerCapture(e.pointerId)
    const p = local(e)
    pointers.set(e.pointerId, p)
    if (pointers.size === 2) {
      const [a, b] = [...pointers.values()]
      pinch = { d: Math.hypot(a.x - b.x, a.y - b.y), k: view.k }
      drag = null
    } else {
      drag = { x: p.x, y: p.y, vx: view.x, vy: view.y, moved: false, id: e.pointerId }
    }
  }

  function moveP(e: PointerEvent) {
    const p = local(e)
    if (pointers.has(e.pointerId)) pointers.set(e.pointerId, p)
    if (pinch && pointers.size === 2) {
      const [a, b] = [...pointers.values()]
      zoomAt((a.x + b.x) / 2, (a.y + b.y) / 2, (pinch.k * Math.hypot(a.x - b.x, a.y - b.y)) / pinch.d / view.k)
      return
    }
    if (drag && drag.id === e.pointerId) {
      if (Math.hypot(p.x - drag.x, p.y - drag.y) > 4) drag.moved = true
      if (drag.moved) {
        grabbing = true
        anim = null
        view = { ...view, x: drag.vx - (p.x - drag.x) / view.k, y: drag.vy - (p.y - drag.y) / view.k }
        dirty = true
        tip = null
        return
      }
    }
    const h = hit(p.x, p.y)
    if (h !== hover) {
      hover = h
      dirty = true
    }
    tip = h ? p : null
  }

  function up(e: PointerEvent) {
    pointers.delete(e.pointerId)
    if (pointers.size < 2) pinch = null
    const d = drag
    drag = null
    grabbing = false
    if (!d || d.id !== e.pointerId || d.moved) return
    const p = local(e)
    const h = hit(p.x, p.y)
    if (h?.data.kind === 'star') {
      const s = h.data.star
      const sibs = (h.parent?.children ?? []).filter((c) => c.data.kind === 'star').map((c) => (c.data as { star: Star }).star)
      onpick?.({ kind: 'star', star: s })
      onplay?.(s, sibs)
      return
    }
    const target = h && h !== focusNode ? h : (focusNode.parent ?? null)
    zoomTo(target)
  }

  function zoomTo(n: N | null) {
    // a click deep inside an unfocused genre goes one level at a time
    let t = n
    while (t && t.depth > focusNode.depth + 1 && t.ancestors().includes(focusNode)) t = t.parent
    const id = !t || t.depth === 0 ? null : idOf(t)
    onfocus(id, t && id !== null ? pathTo(t) : [])
    onpick?.({ kind: 'genre', id })
  }

  function zoomAt(px: number, py: number, factor: number) {
    const minK = fitK() * 0.7
    const maxK = Math.max(minK, 95 / Math.max(0.5, smallestStar))
    const k = Math.min(maxK, Math.max(minK, view.k * factor))
    const x0 = wx(px)
    const y0 = wy(py)
    anim = null
    view = { k, x: x0 - (px - W / 2) / k, y: y0 - (py - H / 2) / k }
    dirty = true
  }

  const smallestStar = $derived(Math.min(10, ...layout.nodes.filter((n) => n.data.kind === 'star').slice(0, 2000).map((n) => n.r)))

  function wheel(e: WheelEvent) {
    e.preventDefault()
    const p = local(e)
    zoomAt(p.x, p.y, Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.0018)))
    tip = null
  }

  // ------------------------------------------------------------------ lifecycle

  // Fly to the focus whenever it (or the layout under it) changes.
  let lastFocusKey = ''
  $effect(() => {
    const n = focusNode
    const key = `${focus}|${focusPath.join(',')}|${layout.nodes.length}|${W}x${H}`
    if (key === lastFocusKey) return
    const first = lastFocusKey === ''
    lastFocusKey = key
    hover = null
    flyTo(viewFor(n), first ? 0 : 750)
  })

  $effect(() => {
    void ui.light
    void picked
    void mine
    void player.track
    readPalette()
  })

  onMount(() => {
    readPalette()
    const ro = new ResizeObserver(([e]) => {
      W = Math.max(240, e.contentRect.width)
      H = Math.max(240, e.contentRect.height)
      dirty = true
    })
    if (box) ro.observe(box)
    raf = requestAnimationFrame(step)
    return () => {
      cancelAnimationFrame(raf)
      ro.disconnect()
    }
  })

  function describe(n: N): string {
    const d = n.data
    if (d.kind === 'star') {
      const s = d.star
      const bits = [s.bpm ? `${Math.round(s.bpm)} BPM` : '', s.key ?? '', s.energy !== null ? `energy ${Math.round(s.energy * 10)}/10` : ''].filter(Boolean)
      return `${s.artist ? s.artist + ' – ' : ''}${s.title}${s.mix ? ` (${s.mix})` : ''}${bits.length ? ' · ' + bits.join(' · ') : ''} · click to play`
    }
    if (d.kind === 'genre') return `${d.name}: ${d.tracks.toLocaleString()} songs in or below${d.direct ? `, ${d.direct.toLocaleString()} directly` : ''}`
    if (d.kind === 'none') return `No genre: ${d.tracks.toLocaleString()} songs`
    return ''
  }

  const label = $derived(
    `Genre universe${focus !== null ? `, zoomed into ${genreName(focusNode.data)}` : ''}. Bubbles are genres sized by songs; stars are songs. The genre list below the map and the table view give the same information.`,
  )
</script>

<div class="uni" bind:this={box} role="group" aria-label={label}>
  <canvas
    bind:this={canvas}
    aria-hidden="true"
    style:width={`${W}px`}
    style:height={`${H}px`}
    class={{ grab: grabbing, point: !!hover }}
    onpointerdown={down}
    onpointermove={moveP}
    onpointerup={up}
    onpointercancel={(e) => {
      pointers.delete(e.pointerId)
      drag = null
      pinch = null
    }}
    onpointerleave={() => {
      hover = null
      tip = null
      dirty = true
    }}
    onwheel={wheel}
  ></canvas>
  {#if hover && tip}
    <div class="tip card" role="presentation" style:left={`${Math.min(tip.x + 14, W - 260)}px`} style:top={`${tip.y + 14}px`}>
      {describe(hover)}
    </div>
  {/if}
</div>

<style>
  .uni {
    position: relative;
    width: 100%;
    height: 100%;
    min-height: 360px;
    border-radius: var(--radius, var(--radius-lg));
    overflow: hidden;
  }
  canvas {
    display: block;
    touch-action: none;
    cursor: zoom-in;
  }
  canvas.point {
    cursor: pointer;
  }
  canvas.grab {
    cursor: grabbing;
  }
  .tip {
    position: absolute;
    pointer-events: none;
    padding: var(--s-3) var(--s-4);
    font-size: var(--t-2);
    max-width: 16rem;
    z-index: 5;
  }
</style>
