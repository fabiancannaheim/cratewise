<script lang="ts">
  // "Did your view change?" (D-119): two songs that sound alike, a yes and, weeks apart, a no to the same genre.
  // The older answer stands left. What each button does is said outright; "both are right" is as good as the others.
  import { ArrowLeft, ArrowRight, Check, Undo2, X } from '@lucide/svelte'
  import { onMount, tick } from 'svelte'
  import { api, errorText } from '../lib/api'
  import { day } from '../lib/format'
  import { titleOf, type Song } from '../lib/games'
  import { currentTime, play, player, seek, toggle } from '../lib/player.svelte'
  import { href } from '../lib/router.svelte'
  import { toast } from '../lib/toast.svelte'
  import { overlayOpen, typing, ui } from '../lib/ui.svelte'
  import { announceEdit } from '../lib/values'
  import EmptyState from '../components/EmptyState.svelte'
  import Loading from '../components/Loading.svelte'
  import PlayCover from '../components/PlayCover.svelte'
  import Waveform from '../components/Waveform.svelte'

  type Said = 'both' | 'newer' | 'older'
  type Pair = { genre_id: number; name: string; yes: Song; no: Song; yes_at: string; no_at: string; newer: 'yes' | 'no' }

  let pairs = $state.raw<Pair[] | null>(null)
  let at = $state(0)
  /** Answers of this visit: where each was given, and its number (null: skipped). */
  let given = $state.raw<{ at: number; number: number | null }[]>([])
  let error = $state<string | null>(null)
  let busy = $state(false)
  let heading = $state<HTMLElement>()

  async function load() {
    error = null
    try {
      pairs = (await api.get<{ questions: Pair[] }>('/api/views')).questions
      at = 0
      given = []
    } catch (e) {
      error = errorText(e)
    }
  }
  onMount(() => {
    void load()
    return () => (ui.deck = null)
  })

  const pair = $derived(pairs?.[at])
  const sides = $derived.by(() => {
    if (!pair) return []
    const yes = { song: pair.yes, yes: true, at: pair.yes_at }
    const no = { song: pair.no, yes: false, at: pair.no_at }
    return pair.newer === 'yes' ? [no, yes] : [yes, no]
  })
  const answered = $derived(given.filter((g) => g.number !== null).length)
  const here = (s: Song) => player.track?.id === s.id
  const hear = (s: Song) => (here(s) ? toggle() : play(s, { startAt: s.start_s, list: () => undefined }))
  // The waveforms on this page are the player: no second one below.
  $effect(() => {
    ui.deck = sides.some((s) => here(s.song)) ? (player.track?.id ?? null) : null
  })

  async function move(to: number) {
    const sounded = player.playing || player.loading
    at = to
    await tick()
    heading?.focus()
    if (sounded && sides[0]) hear(sides[0].song)
  }
  async function run(what: () => Promise<void>) {
    if (busy) return
    busy = true
    try {
      await what()
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    } finally {
      busy = false
    }
  }
  const say = (said: Said) =>
    run(async () => {
      if (!pair) return
      const { number } = await api.post<{ number: number }>('/api/views', { genre_id: pair.genre_id, yes: pair.yes.id, no: pair.no.id, said })
      given = [...given, { at, number }]
      announceEdit()
      await move(at + 1)
    })
  /** All: both songs are the genre. None: neither is. */
  const agree = (yes: boolean) => pair && say((pair.newer === 'yes') === yes ? 'newer' : 'older')
  const skip = () =>
    run(async () => {
      if (!pair) return
      given = [...given, { at, number: null }]
      await move(at + 1)
    })
  const undo = () =>
    run(async () => {
      const last = given.at(-1)
      if (!last) return
      if (last.number !== null) {
        await api.del(`/api/views/${last.number}`)
        announceEdit()
      }
      given = given.slice(0, -1)
      await move(last.at)
    })

  function keydown(e: KeyboardEvent) {
    if (overlayOpen() || typing(e) || e.altKey || e.ctrlKey || e.metaKey || !pairs?.length) return
    const k = e.key.toLowerCase()
    const on = e.target as HTMLElement
    if (k === ' ' && on.closest('button, a, [role="slider"]')) return
    if (k === 'z') void undo()
    else if (!pair) return
    else if (k === '1' || k === '2') hear(sides[Number(k) - 1].song)
    else if (k === 'y') void agree(true)
    else if (k === 'n') void agree(false)
    else if (k === 'b') void say('both')
    else if (k === 's') void skip()
    else if (k === ' ') hear(sides.find((s) => here(s.song))?.song ?? sides[0].song)
    else return
    e.preventDefault()
    e.stopPropagation() // the player bar listens for the same keys
  }
</script>

<svelte:window onkeydowncapture={keydown} />

<div class="views">
  <header>
    <a class="button ghost icon" href={href('games')} aria-label="Back to the genre games" title="Back to the genre games"><ArrowLeft size={18} /></a>
    <span class="name">Did your view change?</span>
    {#if pair && pairs}<span class="num muted">{at + 1} of {pairs.length}</span>{/if}
  </header>

  {#if error || !pairs}
    <Loading {error} onretry={load} />
  {:else if !pairs.length}
    <EmptyState title="Your answers agree with each other" text="When two songs sound alike and you give them different answers weeks apart, Cratewise asks here which one holds.">
      <a class="button" href={href('games')}>Play with your genres</a>
    </EmptyState>
  {:else if !pair}
    <section class="end">
      <h1 tabindex="-1" bind:this={heading}>That’s all</h1>
      <p class="muted">{answered ? `${answered} ${answered === 1 ? 'answer' : 'answers'} settled.` : 'Nothing was changed.'}{given.length > answered ? ' What you skipped comes back next time.' : ''}</p>
      <div class="acts">
        <a class="button primary big" href={href('games')}>Play with your genres</a>
        <button class="big ghost" disabled={busy || !given.length} onclick={undo}><Undo2 size={18} /> Undo <kbd>Z</kbd></button>
      </div>
    </section>
  {:else}
    <div class="ask">
      <h1 tabindex="-1" bind:this={heading}>Are these both {pair.name}?</h1>
      <p class="muted">They sound alike, but you gave them different answers.</p>
    </div>
    <div class="pair">
      {#each sides as s, i (s.song.id)}
        {#if i}<ArrowRight class="then" size={24} aria-hidden="true" />{/if}
        <section aria-label={`Song ${i + 1}`}>
          <PlayCover trackId={s.song.id} seed={s.song.artist} size="fill" name={s.song.title} on={here(s.song) && player.playing} onclick={() => hear(s.song)} />
          <div class="text">
            <b title={titleOf(s.song)}>{titleOf(s.song)}</b>
            <span class="muted">{s.song.artist ?? 'Unknown artist'}</span>
          </div>
          <Waveform trackId={s.song.id} duration={s.song.duration_s ?? 0} position={here(s.song) ? player.time : null} getPosition={currentTime} animate={here(s.song) && player.playing} height={48}
            onseek={(t) => (here(s.song) ? seek(t) : play(s.song, { startAt: t, list: () => undefined }))} />
          <p class="said">{#if s.yes}<Check size={18} />{:else}<X size={18} />{/if}<span><b>{s.yes ? pair.name : `Not ${pair.name}`}</b> <span class="muted">{day(s.at)}</span></span></p>
        </section>
      {/each}
    </div>
    {#if player.error}<p class="error">{player.error}</p>{/if}
    <div class="acts">
      <button class="big" disabled={busy} onclick={() => agree(true)}>Both are {pair.name} <kbd>Y</kbd></button>
      <button class="big" disabled={busy} onclick={() => agree(false)}>Neither is <kbd>N</kbd></button>
      <button class="big" disabled={busy} onclick={() => say('both')}>Both answers are right <kbd>B</kbd></button>
      <button class="big ghost" disabled={busy} onclick={skip}>Skip <kbd>S</kbd></button>
      <button class="big ghost" disabled={busy || !given.length} onclick={undo}><Undo2 size={18} /> Undo <kbd>Z</kbd></button>
    </div>
  {/if}
</div>

<style>
  .views {
    height: 100%;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: var(--s-6);
    max-width: 1000px;
    margin: 0 auto;
    padding: var(--s-6) var(--s-7) var(--s-8);
  }
  .views > :global(*) {
    flex-shrink: 0;
  }
  header,
  .acts {
    display: flex;
    align-items: center;
    gap: var(--s-4);
  }
  .name {
    font-weight: 600;
  }
  header .num {
    margin-left: auto;
  }
  h1 {
    margin: 0;
    font-size: var(--t-6);
    outline: none;
  }
  .ask {
    text-align: center;
  }
  .ask p,
  .end p {
    margin: var(--s-3) 0 0;
  }
  .pair {
    display: grid;
    grid-template-columns: minmax(0, 300px) auto minmax(0, 300px);
    justify-content: center;
    align-items: center;
    gap: var(--s-6);
  }
  .pair :global(.then) {
    color: var(--muted);
  }
  .pair section {
    display: grid;
    align-content: start;
    gap: var(--s-4);
    padding: var(--s-5);
    border-radius: var(--radius-lg);
    background: var(--surface);
  }
  .text {
    display: grid;
    gap: var(--s-2);
    min-width: 0;
  }
  .text > * {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .said {
    display: flex;
    align-items: center;
    gap: var(--s-3);
    margin: 0;
    font-size: var(--t-4);
    overflow-wrap: anywhere;
  }
  .said .muted {
    margin-left: var(--s-2);
    font-size: var(--t-3);
  }
  .acts {
    justify-content: center;
    flex-wrap: wrap;
  }
  .end {
    display: grid;
    gap: var(--s-5);
  }
  .end .acts {
    justify-content: flex-start;
  }
</style>
