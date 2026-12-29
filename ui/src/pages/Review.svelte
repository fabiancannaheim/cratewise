<script lang="ts">
  // Review (U9): what waits for a yes or no, one question at a time, by ear and by key.
  // A question is often for many songs at once. Every answer can be undone (lib/review).
  import { ArrowLeft, Undo2 } from '@lucide/svelte'
  import { onMount, tick } from 'svelte'
  import Artwork from '../components/Artwork.svelte'
  import Ask from '../components/review/Ask.svelte'
  import Start from '../components/review/Start.svelte'
  import Wall from '../components/review/Wall.svelte'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { player } from '../lib/player.svelte'
  import { follow, listen, review, songs, title, type Detail, type Kind, type Question } from '../lib/review.svelte'
  import { href, navigate, route } from '../lib/router.svelte'
  import { toast } from '../lib/toast.svelte'
  import { overlayOpen, typing, ui } from '../lib/ui.svelte'

  // Links from other pages go straight to the questions: ?kind=genre, ?field=label, ?track=12
  const field = $derived(route.params.get('field'))
  const track = Number(route.params.get('track')) || null

  let started = $state(false)
  let only = $state<Kind | null>(null)
  let total = $state(0)
  let single = $state<string | null>(null) // the question answered song by song
  let wall = $state(false)
  let at = $state(0)
  let out = $state.raw(new Set<number>())
  let picks = $state.raw(new Set<number>())
  let back = $state(false)
  let heading = $state<HTMLElement>()
  let wallView = $state<ReturnType<typeof Wall>>()

  const open = $derived(review.questions.filter((q) => !only || q.kind === only))
  const q = $derived<Question | undefined>(open[0])
  const ids = $derived(q?.ids ?? [])
  const one = $derived(!!q && (q.kind === 'recording' || q.how === 'check' || single === q.key || ids.length === 1))
  const spot = $derived(Math.min(at, Math.max(0, ids.length - 1)))
  const id = $derived(ids[spot])
  const song = $derived(q && review.song(q, id))
  const near = $derived(ids.length > 2 ? [ids[(spot + 2) % ids.length], ids[(spot + 1) % ids.length]] : [])
  const done = $derived(Math.max(0, total - open.length))
  const better = $derived([...new Set(review.history.flatMap((d) => d.yes))])
  const answers = $derived(review.history.filter((d) => !d.later).length)
  const later = $derived(review.later.filter((x) => !only || x.kind === only))

  onMount(() => {
    const old: Record<string, Kind> = { genres: 'genre', details: 'detail', recordings: 'recording' }
    const kind = (route.params.get('kind') as Kind | null) ?? old[route.params.get('tab') ?? ''] ?? (field ? 'detail' : null)
    void review.load(field).then(() => {
      const mine = track ? review.questions.find((x) => x.ids.includes(track) && (!kind || x.kind === kind)) : undefined
      if (kind || mine) start(kind, mine)
    })
    const stop = whenJobFinishes((job) => {
      // In the middle of the questions nothing moves; the start page shows what is new.
      if (!started) void review.load(field)
      if (job.kind !== 'genre_hints') return
      const n = (job.result as { genre_questions?: number } | null)?.genre_questions ?? 0
      if (job.status !== 'completed') toast(job.message ?? 'That stopped.', { tone: 'error' })
      else toast(n ? `${n.toLocaleString()} genre${n === 1 ? '' : 's'} suggested from your library.` : 'No clear genre found among your other songs.')
    })
    return () => {
      stop()
      ui.deck = null
    }
  })

  // The songs in front, those around them, and the next question's first are fetched ahead.
  $effect(() => {
    if (!started || !q) return
    void review.need(q, [id, ...ids.slice(Math.max(0, spot - 3), spot + 12)], field)
    if (open[1]) void review.need(open[1], open[1].ids.slice(0, 3), field)
  })
  // The big waveform here is the player: no second one below.
  $effect(() => {
    ui.deck = started && q ? (player.track?.id ?? null) : null
  })
  // Another song: its first suggestion for every detail is ticked.
  $effect(() => {
    const seen = new Set<string>()
    picks = new Set((song?.values ?? []).filter((d) => !seen.has(d.field) && seen.add(d.field)).map((d) => d.id))
  })

  // The address can change while the page is open: other questions belong to it.
  let asked = field
  $effect(() => {
    if (field === asked) return
    asked = field
    started = false
    void review.load(field).then(() => field && field === asked && start('detail'))
  })

  function start(kind: Kind | null, first?: Question) {
    only = kind
    if (first) review.toFront(first)
    total = review.questions.filter((x) => !kind || x.kind === kind).length
    started = total > 0
    reset()
  }
  function reset() {
    at = 0
    out = new Set()
    wall = false
    void tick().then(() => heading?.focus())
  }
  function toStart() {
    review.bringBack()
    started = false
    if (route.params.size) navigate('review')
  }

  function group(x: Question, yes: number[], no: number[], instead = false) {
    if (instead) {
      const text = `${x.name} instead of ${x.other} for ${songs(yes.length)}${no.length ? `, ${no.length.toLocaleString()} stay as they are` : ''}.`
      return review.answer(x, [...yes, ...no], yes, { kind: 'genre', genre_id: x.genre_id, instead: yes, no }, text)
    }
    const what = x.kind === 'genre' ? x.name! : title(x)
    const text = !yes.length ? `Not ${what}: ${songs(no.length)}.` : `${what} for ${songs(yes.length)}${no.length ? `, not for ${no.length.toLocaleString()}` : ''}.`
    const body = x.kind === 'genre' ? { kind: 'genre', genre_id: x.genre_id, yes, no } : { kind: 'detail', key: x.key, field, yes, no }
    review.answer(x, [...yes, ...no], yes, body, text)
  }

  function moveOn(before: Question) {
    back = false
    const same = open[0]?.key === before.key
    if (!same) reset()
    else void tick().then(() => heading?.focus())
    follow(open[0] && review.song(open[0], open[0].ids[same ? Math.min(at, open[0].ids.length - 1) : 0]))
  }

  function say(v: 'yes' | 'swap' | 'no' | 'later') {
    if (!q) return
    const x = q
    if (v === 'later') review.answer(x, one && x.kind !== 'recording' ? [id] : ids, [], null, 'Left for later.')
    else if (x.kind === 'recording') {
      if (v === 'yes') {
        const best = song?.candidates?.[0]
        return best && choose(best.mbid)
      }
      review.answer(x, ids, [], { kind: 'recording', no: ids, recording_mbid: null }, 'None of these recordings.')
    } else if (one && x.kind === 'detail') {
      if (!song) return
      const all = (song.values ?? []).map((d) => d.id)
      const accept = v === 'yes' ? [...picks] : []
      review.answer(x, [id], accept.length ? [id] : [], { kind: 'values', accept, reject: all.filter((n) => !accept.includes(n)) }, accept.length ? `${title(x)} saved.` : `${title(x)} left as it was.`)
    } else if (one) group(x, v === 'no' ? [] : [id], v === 'no' ? [id] : [], v === 'swap')
    else group(x, v === 'no' ? [] : ids.filter((n) => !out.has(n)), v === 'no' ? ids : ids.filter((n) => out.has(n)), v === 'swap')
    moveOn(x)
  }
  function choose(mbid: string) {
    if (!q) return
    const x = q
    const name = song?.candidates?.find((c) => c.mbid === mbid)?.title
    review.answer(x, ids, ids, { kind: 'recording', yes: ids, recording_mbid: mbid }, `Recording chosen${name ? `: ${name}` : ''}.`)
    moveOn(x)
  }
  function pick(d: Detail) {
    const next = new Set(picks)
    if (!next.delete(d.id)) {
      // One value per detail.
      for (const x of song?.values ?? []) if (x.field === d.field) next.delete(x.id)
      next.add(d.id)
    }
    picks = next
  }
  function flip(n: number) {
    const next = new Set(out)
    if (!next.delete(n)) next.add(n)
    out = next
  }
  function show(i: number) {
    at = (i + ids.length) % ids.length
    follow(q && review.song(q, ids[at]))
  }
  function undo() {
    back = true
    if (!review.history.length) return
    void review.undo()
    reset()
  }

  function keydown(e: KeyboardEvent) {
    if (overlayOpen() || typing(e) || e.altKey) return
    const k = e.key.toLowerCase()
    const on = e.target as HTMLElement
    if (e.ctrlKey || e.metaKey) {
      if (k !== 'z' || !started) return
      undo()
    } else if ((k === ' ' || k === 'enter') && on.closest('button, a, [role="slider"]')) return // they do it themselves
    else if (k.startsWith('arrow') && on.closest('[role="slider"]')) return
    else if (!started) {
      if (k !== 'enter' || !review.questions.length) return
      start(null)
    } else if (k === 'z') undo()
    else if (!q) return
    else if (wall) {
      if (k === 'escape' || k === 't') ((wall = false), void tick().then(() => heading?.focus()))
      else if (k === 'enter' || k === 'y') say('yes')
      else if (!wallView?.key(k)) return
    } else if (k === ' ') song && listen(song)
    else if (k === 'arrowright' && ids.length > 1) show(spot + 1)
    else if (k === 'arrowleft' && ids.length > 1) show(spot - 1)
    else if (k === 'escape') toStart()
    else if (k === 'y' || k === 'enter') say('yes')
    else if (k === 'n') say('no')
    else if (k === 'i' && q.other) say('swap')
    else if (k === 's') say('later')
    else if (k === 'o' && ids.length > 1 && q.kind !== 'recording') single = one ? null : q.key
    else if (k === 't' && !one) toWall()
    else if (/^[1-9]$/.test(k)) {
      const c = q.kind === 'recording' ? song?.candidates?.[+k - 1] : undefined
      const d = one ? song?.values?.[+k - 1] : undefined
      if (c) choose(c.mbid)
      else if (d && song!.values!.length > 1) pick(d)
      else return
    } else return
    e.preventDefault() // the player bar listens for the same keys
  }
  function toWall() {
    wall = true
    void tick().then(() => heading?.focus())
  }
</script>

<svelte:window onkeydowncapture={keydown} />

{#if review.error}
  <div class="page"><h1>Review</h1><p class="error">{review.error}</p><button onclick={() => review.load(field)}>Try again</button></div>
{:else if !review.loaded}
  <div class="page" aria-busy="true"></div>
{:else if !started}
  <div class="scroll"><Start onstart={start} onyes={(x, yes) => group(x, yes ? x.ids : [], yes ? [] : x.ids)} /></div>
{:else if q}
  <div class="flow">
    <div class="top">
      <button class="ghost" onclick={toStart} title="Back to all questions (Esc)"><ArrowLeft size={16} /> All questions</button>
      <div class="bar" role="progressbar" aria-label="Questions answered" aria-valuemin={0} aria-valuemax={total} aria-valuenow={done}><i style:width="{(100 * done) / Math.max(1, total)}%"></i></div>
      <span class="num muted">{open.length.toLocaleString()} to go</span>
    </div>
    {#if wall}
      <Wall bind:this={wallView} bind:at bind:heading {q} {field} {out} onflip={flip} onall={() => (out = new Set(out.size === ids.length ? [] : ids))} onyes={() => say('yes')} onclose={() => (wall = false)} />
    {:else}
      <Ask bind:heading {q} {id} {ids} at={spot} {song} {near} {one} {out} {picks} {back} onpick={pick} onsay={say} onchoose={choose} onwall={toWall} onsingle={() => (single = one ? null : q.key)} onat={show} />
    {/if}
  </div>
{:else}
  <div class="scroll end">
    <h1 tabindex="-1" bind:this={heading}>{later.length ? 'That’s it for now' : 'That’s all of them'}</h1>
    <p class="lead">
      {#if better.length}{songs(better.length)} got better with {answers === 1 ? 'one answer' : `${answers.toLocaleString()} answers`}.{:else if answers}{answers === 1 ? 'One answer' : `${answers.toLocaleString()} answers`} saved.{/if}
      {#if later.length}{later.length === 1 ? 'One question is' : `${later.length} questions are`} left for later.{/if}
    </p>
    <div class="go">
      <a class="button big primary" href={href('library')}>Back to the library</a>
      {#if review.questions.length || later.length}<button class="big" onclick={toStart}>{later.length ? 'Go on with those' : 'The other questions'}</button>{/if}
      {#if review.history.length}<button class="big ghost" onclick={undo}><Undo2 size={18} /> Undo the last one <kbd>Z</kbd></button>{/if}
    </div>
    <div class="covers" aria-hidden="true">{#each better.slice(0, 40) as n, i (n)}<span style:animation-delay="calc(var(--fast) * {i * 0.1})"><Artwork trackId={n} size="fill" seed={String(n)} /></span>{/each}</div>
  </div>
{/if}

<style>
  .scroll {
    height: 100%;
    overflow: auto;
  }
  .flow {
    height: 100%;
    display: flex;
    flex-direction: column;
    max-width: 1360px;
    margin: 0 auto;
    padding: var(--s-4) var(--s-8) var(--s-5);
  }
  .top {
    flex: none;
    display: flex;
    align-items: center;
    gap: var(--s-6);
  }
  .top .muted {
    font-size: var(--t-2);
  }
  .bar {
    flex: 1;
    height: 4px;
    border-radius: var(--radius-sm);
    background: var(--surface-3);
  }
  .bar i {
    display: block;
    height: 100%;
    border-radius: var(--radius-sm);
    background: var(--text);
    transition: width var(--slow) var(--ease);
  }
  .end {
    padding: min(9vh, calc(var(--s-9) * 1.8)) var(--s-8) var(--s-9);
  }
  .end > * {
    max-width: 1120px;
    margin-left: auto;
    margin-right: auto;
  }
  .end h1 {
    margin-top: 0;
    margin-bottom: 0;
    font-size: var(--t-7);
  }
  .end h1:focus-visible {
    outline: none;
  }
  .lead {
    margin-top: var(--s-5);
    font-size: var(--t-4);
    color: var(--muted);
  }
  .go {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-4);
    margin-top: var(--s-8);
  }
  .covers {
    display: grid;
    grid-template-columns: repeat(10, 1fr);
    gap: var(--s-4);
    margin-top: var(--s-8);
  }
  .covers span {
    animation: cw-rise var(--slow) var(--ease) backwards;
  }
</style>
