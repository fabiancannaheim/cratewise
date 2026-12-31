<script lang="ts">
  // The yardstick (D-115): one song, its genre by ear, the next song. Only for measuring; the page never shows what
  // Cratewise believes. Typing narrows the genres down, Enter takes the first one, Enter again goes on.
  import { ArrowLeft, CircleHelp, SkipForward, Undo2 } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { api, errorText } from '../lib/api'
  import { duration } from '../lib/format'
  import { genreState, loadGenres, searchGenres, type GenreNode } from '../lib/genres.svelte'
  import { currentTime, play, player, seek, toggle, type Playing } from '../lib/player.svelte'
  import { toast } from '../lib/toast.svelte'
  import { overlayOpen, typing, ui } from '../lib/ui.svelte'
  import Artwork from '../components/Artwork.svelte'
  import Loading from '../components/Loading.svelte'
  import PlayIcon from '../components/PlayIcon.svelte'
  import Waveform from '../components/Waveform.svelte'

  type Song = Playing & { entry: number; title: string; start_s: number }
  type Result = { songs: number; unknown: number; borderline: number; again: { same: number; near: number; of: number }; genres: { name: string; songs: number }[] }
  type Asked = { total: number; done: number; last: number | null; song: Song | null; result: Result | null }
  const URL = '/api/yardstick'
  const JUMP_S = 30

  let asked = $state.raw<Asked | null>(null)
  let error = $state<string | null>(null)
  let busy = $state(false)
  let words = $state<string[]>([]) // the main genre, then the second one
  let borderline = $state(false)
  let text = $state('')
  let field = $state<HTMLInputElement | null>(null)

  async function load() {
    error = null
    try {
      await loadGenres()
      asked = await api.get<Asked>(URL)
    } catch (e) {
      error = errorText(e)
    }
  }
  onMount(() => {
    void load()
    return () => (ui.deck = null)
  })

  const song = $derived(asked?.song ?? null)
  const here = $derived(!!song && player.track?.id === song.id)
  // The waveform on this page is the player: no second one below.
  $effect(() => {
    ui.deck = here ? (song?.id ?? null) : null
  })
  const hear = () => song && play(song, { startAt: song.start_s, list: () => undefined })

  async function go(request: () => Promise<Asked>) {
    if (busy) return
    busy = true
    try {
      const next = await request()
      const sounded = player.playing || player.loading
      asked = next
      words = []
      borderline = false
      text = ''
      if (next.song && (sounded || next.done === 0)) hear()
      field?.focus()
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    } finally {
      busy = false
    }
  }
  const begin = () => go(() => api.post<Asked>(`${URL}/begin`, {}))
  const say = (sure: 'clear' | 'borderline' | 'unknown') =>
    song && go(() => api.put<Asked>(`${URL}/${song.entry}`, { sure, genre: words[0] ?? null, second: words[1] ?? null }))
  const next = () => words.length && say(borderline ? 'borderline' : 'clear')
  const undo = () => asked?.last && go(() => api.del<Asked>(`${URL}/${asked!.last}`))

  function choose(name: string) {
    if (words.includes(name)) words = words.filter((w) => w !== name)
    else words = [...words, name].slice(-2)
    text = ''
    field?.focus()
  }

  // ---- the genres, by the branch they live in
  const branches = $derived.by(() => {
    const tree = genreState.tree
    if (!tree) return []
    const seen = new Set<number>()
    const below = (n: GenreNode): GenreNode[] =>
      n.children.flatMap((id) => {
        const c = genreState.byId.get(id)
        if (!c || seen.has(id)) return []
        seen.add(id)
        return [c, ...below(c)]
      })
    const tops = tree.nodes.filter((n) => !n.parents.length)
    const heads = tops.flatMap((t) => [t, ...t.children.map((id) => genreState.byId.get(id)!).filter((c) => c?.children.length)])
    for (const h of heads) seen.add(h.id)
    // The narrow branches first, so that a genre stands with its nearest family.
    const lists = new Map(heads.toReversed().map((h) => [h.id, below(h)]))
    return heads
      .filter((h, i) => heads.indexOf(h) === i)
      .map((head) => ({ head, list: lists.get(head.id)!.toSorted((a, b) => a.name.localeCompare(b.name)) }))
      .sort((a, b) => b.list.length - a.list.length)
  })
  const hits = $derived(text.trim() && genreState.tree ? searchGenres(genreState.tree, text, 8) : [])
  const word = $derived(text.trim().replace(/\s+/g, ' '))
  const known = $derived(hits.some((h) => h.node.name.toLowerCase() === word.toLowerCase()))

  function keydown(e: KeyboardEvent) {
    if (overlayOpen() || !song || e.altKey) return
    const inField = e.target === field
    if (!inField && typing(e)) return
    const on = e.target as HTMLElement
    const control = !inField && !!on.closest('button, a, [role="slider"]')
    if (e.ctrlKey || e.metaKey) {
      if (e.key.toLowerCase() !== 'z' || text) return
      void undo()
    } else if (e.key === ' ' && !text && !control) here ? toggle() : hear()
    else if (e.key === 'Enter' && !control) {
      if (word) choose(hits[0]?.node.name ?? word)
      else void next()
    } else if (e.key === 'Backspace' && !text && words.length) words = words.slice(0, -1)
    else if (e.key === 'ArrowDown') void say('unknown')
    else if (e.key === 'ArrowUp') borderline = !borderline
    else if (e.key === 'ArrowRight' && !text && !on.closest('[role="slider"]')) jump()
    else {
      if (!inField && e.key.length === 1 && e.key !== ' ') field?.focus() // typing starts anywhere
      return
    }
    e.preventDefault()
    e.stopPropagation() // the player bar listens for the same keys
  }
  function jump() {
    if (!song) return
    if (!here) return hear()
    const to = currentTime() + JUMP_S
    seek(to < (song.duration_s ?? 0) - 5 ? to : 0)
  }
  const pct = (n: number, of: number) => Math.round((100 * n) / of)
</script>

<svelte:window onkeydowncapture={keydown} />

{#snippet chip(name: string, head = false)}
  {@const at = words.indexOf(name)}
  <button class={['chip', { head, on: at >= 0 }]} aria-pressed={at >= 0} onclick={() => choose(name)}>{name}{#if at === 1}<small>second</small>{/if}</button>
{/snippet}

<div class="page">
  <header>
    <button class="ghost icon" aria-label="Back" title="Back" onclick={() => window.history.back()}><ArrowLeft size={18} /></button>
    {#if song}
      <span class="name">Yardstick</span>
      <div class="bar" role="progressbar" aria-label="Songs" aria-valuemin={0} aria-valuemax={asked!.total} aria-valuenow={asked!.done}><i style:width="{(100 * asked!.done) / asked!.total}%"></i></div>
      <span class="num muted">{asked!.done} of {asked!.total}</span>
    {:else}<h1 class="name">Yardstick</h1>{/if}
  </header>

  {#if error}
    <Loading {error} onretry={load} />
  {:else if !asked}
    <Loading />
  {:else if !asked.total}
    <section class="intro">
      <h2>What genre is it, to your ear?</h2>
      <p>
        You hear up to 200 of your songs and say what each one is. About 25 seconds a song is enough, so it takes around an hour and a
        half in all. Stop whenever you like: it goes on where you left off.
      </p>
      <p>
        With this Cratewise measures which way of recognising genres is right most often <em>for you</em>. So these answers are never used
        to learn from, and they don’t change the genres of your songs.
      </p>
      <p>There is no wrong answer. If your word is missing, just type it. Some songs come back later, to see how steady an answer is.</p>
      <button class="primary big" disabled={busy} onclick={begin}>Start listening</button>
    </section>
  {:else if song}
    <section class="song" aria-label="Song">
      <button class="cover" aria-label="{here && player.playing ? 'Pause' : 'Listen to'} {song.title}" onclick={() => (here ? toggle() : hear())}>
        <Artwork trackId={song.id} size="fill" seed={song.artist} radius="var(--radius-lg)" />
        <span class="disc"><PlayIcon playing={here && player.playing} size={26} /></span>
      </button>
      <div class="text">
        <h1 title={song.title}>{song.title}{song.mix ? ` (${song.mix})` : ''}</h1>
        <span class="muted clip">{song.artist ?? 'Unknown artist'}</span>
        <Waveform trackId={song.id} duration={song.duration_s ?? 0} position={here ? player.time : null} getPosition={currentTime} animate={here && player.playing} height={56}
          onseek={(t) => (here ? seek(t) : play(song, { startAt: t, list: () => undefined }))} />
        <div class="line">
          <button class="ghost" onclick={jump}><SkipForward size={16} /> {JUMP_S} seconds on <kbd>→</kbd></button>
          <span class="num muted">{duration(song.duration_s)}</span>
        </div>
        {#if here && player.error}<p class="error">{player.error}</p>{/if}
      </div>
    </section>

    <section class="say" aria-label="Your answer">
      <div class="line">
        <input class="find" bind:this={field} bind:value={text} placeholder={words.length ? 'A second genre, or Enter to go on' : 'Type a genre, or choose one below'} aria-label="Genre" autocomplete="off" spellcheck="false" />
        <button class={['big', { on: borderline }]} aria-pressed={borderline} disabled={busy} title="It is this genre, but only just" onclick={() => (borderline = !borderline)}>Borderline <kbd>↑</kbd></button>
        <button class="big" disabled={busy} onclick={() => say('unknown')}><CircleHelp size={18} /> Can’t tell <kbd>↓</kbd></button>
        <button class="big ghost" disabled={busy || !asked.last} onclick={undo}><Undo2 size={18} /> Undo</button>
        <button class="primary big" disabled={busy || !words.length} onclick={next}>Next <kbd>↵</kbd></button>
      </div>
      <p class="chosen" role="status">
        {#if words.length}<b>{words[0]}</b>{words[1] ? `, also ${words[1]}` : ''}{borderline ? ', borderline' : ''}{:else}<span class="muted">Nothing chosen yet</span>{/if}
      </p>
      {#if word}
        <div class="chips" aria-label="Matching genres" role="group">
          {#each hits as h (h.node.id)}{@render chip(h.node.name)}{/each}
          {#if !known}<button class="chip own" onclick={() => choose(word)}>My own word: “{word}”</button>{/if}
        </div>
      {:else}
        <div class="branches">
          {#each branches as b (b.head.id)}
            <div class="chips" role="group" aria-label={b.head.name}>
              {@render chip(b.head.name, true)}
              {#each b.list as g (g.id)}{@render chip(g.name)}{/each}
            </div>
          {/each}
        </div>
      {/if}
    </section>
  {:else if asked.result}
    {@const r = asked.result}
    <section class="intro">
      <h2>Done. Thank you for listening to {r.songs} songs!</h2>
      <p>
        {#if r.again.of}When a song came back, you said the same {r.again.same} of {r.again.of} times ({pct(r.again.same, r.again.of)} %){r.again.near ? `, and something close ${r.again.near} times` : ''}. No method can be expected to do better than that.{/if}
        {#if r.unknown}{r.unknown} songs were hard to tell.{/if}
        {#if r.borderline}{r.borderline} were borderline.{/if}
      </p>
      <ul>
        {#each r.genres as g (g.name)}<li><span>{g.name}</span><span class="track"><i style:width="{(100 * g.songs) / r.genres[0].songs}%"></i></span><b class="num">{g.songs}</b></li>{/each}
      </ul>
      <button class="big" disabled={busy} onclick={undo}><Undo2 size={18} /> Change the last answer</button>
    </section>
  {:else}
    <section class="intro"><h2>The songs of the yardstick aren’t in the library at the moment</h2><p>It goes on when they are back.</p></section>
  {/if}
</div>

<style>
  .page {
    height: 100%;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: var(--s-6);
    max-width: 1200px;
    margin: 0 auto;
    padding: var(--s-6) var(--s-7) var(--s-8);
  }
  .page > * {
    flex-shrink: 0;
  }
  header,
  .line {
    display: flex;
    align-items: center;
    gap: var(--s-4);
  }
  .name {
    margin: 0;
    font-size: var(--t-3);
    font-weight: 600;
  }
  .bar {
    flex: 1;
    height: 4px;
    border-radius: var(--radius-sm);
    background: var(--surface-3);
  }
  .bar i,
  .track i {
    display: block;
    height: 100%;
    border-radius: var(--radius-sm);
    background: var(--text);
    transition: width var(--slow) var(--ease);
  }
  .intro {
    max-width: 680px;
    margin: var(--s-7) auto 0;
  }
  .intro h2 {
    margin: 0 0 var(--s-5);
    font-size: var(--t-6);
  }
  .intro p {
    margin: 0 0 var(--s-5);
  }
  .song {
    display: grid;
    grid-template-columns: 160px minmax(0, 1fr);
    gap: var(--s-6);
    padding: var(--s-6);
    border-radius: var(--radius-lg);
    background: var(--surface);
  }
  .cover {
    position: relative;
    align-self: start;
    width: 100%;
    height: auto;
    padding: 0;
    background: none;
    border-radius: var(--radius-lg);
  }
  .disc {
    position: absolute;
    inset: 0;
    display: grid;
    place-items: center;
    width: 60px;
    height: 60px;
    margin: auto;
    border-radius: var(--r-full);
    background: var(--picture);
    color: var(--picture-text);
    opacity: 0.86;
  }
  .cover:hover .disc {
    opacity: 1;
  }
  .text {
    display: grid;
    align-content: start;
    gap: var(--s-3);
    min-width: 0;
  }
  .text h1 {
    margin: 0;
    overflow: hidden;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    -webkit-box-orient: vertical;
    font-size: var(--t-5);
    overflow-wrap: anywhere;
  }
  .text .line {
    justify-content: space-between;
    font-size: var(--t-2);
  }
  .find {
    flex: 1;
    min-width: 0;
    height: 44px;
  }
  .chosen {
    margin: var(--s-4) 0;
    font-size: var(--t-4);
  }
  .branches {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-5) var(--s-7);
  }
  .chips {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-3);
  }
  .chip {
    font-weight: 400;
  }
  .chip.head {
    font-weight: 600;
  }
  .chip small {
    margin-left: var(--s-2);
    font-size: var(--t-1);
  }
  .on {
    background: var(--accent);
    color: var(--accent-text);
  }
  ul {
    display: grid;
    gap: var(--s-3);
    margin: 0 0 var(--s-6);
    padding: 0;
    list-style: none;
  }
  li {
    display: grid;
    grid-template-columns: 220px minmax(0, 1fr) 40px;
    align-items: center;
    gap: var(--s-4);
  }
  li b {
    text-align: right;
  }
  .track {
    height: 12px;
    border-radius: var(--radius-sm);
    background: var(--surface-3);
  }
</style>
