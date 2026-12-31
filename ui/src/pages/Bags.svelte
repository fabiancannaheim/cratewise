<script lang="ts">
  // The user's base vision (D-132): which few record bags would the music go into? Cratewise lays out a first guess
  // from the songs and from what is commonly known; everything can be moved, by hand or by menu. It becomes the genre
  // tree in one step, and one Undo takes it back.
  import { ArrowLeft, ArrowRight, Check, Ellipsis, Pencil, Plus, Undo2, X } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { api, errorText } from '../lib/api'
  import { ask } from '../lib/ask.svelte'
  import { add, bagsOf, branches, copy, isAbove, packed, put, same, setBag, setLevel, start, toSend, type Bag, type Choice, type Doubt, type Draft, type Genre, type Meant, type Plan } from '../lib/bags'
  import { plural } from '../lib/format'
  import { genreChange, seriesColor, undoGenreStep } from '../lib/genres.svelte'
  import type { Song } from '../lib/games'
  import { fromList, play, player } from '../lib/player.svelte'
  import { href, navigate } from '../lib/router.svelte'
  import { toast } from '../lib/toast.svelte'
  import { overlayOpen, typing } from '../lib/ui.svelte'
  import Artwork from '../components/Artwork.svelte'
  import Dialog from '../components/Dialog.svelte'
  import EmptyState from '../components/EmptyState.svelte'
  import Loading from '../components/Loading.svelte'
  import Menu, { below, type MenuItem } from '../components/Menu.svelte'
  import PageHeader from '../components/PageHeader.svelte'
  import PlayCover from '../components/PlayCover.svelte'

  let draft = $state.raw<Draft | null>(null)
  let error = $state<string | null>(null)
  let plan = $state.raw<Plan | null>(null)
  let before = $state.raw<Plan[]>([])
  let part = $state<'bags' | 'words' | 'done'>('bags')
  let busy = $state(false)
  let result = $state.raw<{ bags: number; genres: number; step: number; vague: { id: number; songs: number } | null } | null>(null)

  async function load() {
    error = null
    try {
      draft = await api.get<Draft>('/api/record-bags')
      plan = start(draft)
      before = []
      meant = new Map()
      unused = new Map()
      part = 'bags'
    } catch (e) {
      error = errorText(e)
    }
  }
  let noLookup = $state(false)
  onMount(() => {
    void load()
    void api.get<{ discogs: boolean }>('/api/record-bags/status').then((r) => (noLookup = !r.discogs), () => {})
  })

  const view = $derived(plan ? packed(plan) : null)
  // A colour stays with its bag as long as the bag is there.
  const hues = $derived.by(() => {
    const own = (view?.bags ?? []).filter((b) => !b.split.length)
    const at = new Map([...own].slice(0, 8).sort((a, b) => a.key - b.key).map((b, i) => [b.key, i]))
    return (b: number) => (at.has(b) ? seriesColor(at.get(b)!) : 'var(--series-other)')
  })

  function change(fn: (p: Plan) => void | boolean): boolean {
    const p = copy(plan!)
    if (fn(p) === false) return false
    before = [...before, plan!]
    plan = p
    return true
  }
  function undo() {
    if (!before.length) return
    plan = before.at(-1)!
    before = before.slice(0, -1)
  }
  /** As the bag is called on this page. */
  const shownAs = (k: number) => (view?.bags.find((b) => b.key === k)?.rest ? `Other ${nameOf(k)}` : nameOf(k))
  const nameOf = (k: number) => plan!.genres.get(k)?.name ?? ''
  /** What most people would say, if this place is another one. */
  function others(g: Genre): string | null {
    const all = plan!
    const usual = g.usual.filter((n) => ![...all.genres.values()].some((x) => same(x.name, n) && isAbove(all, x.key, g.key)))
    return usual.length ? usual.join(' and ') : null
  }
  function move(g: number, into: number | null, also = false) {
    if (into === g || (into !== null && !also && plan!.genres.get(g)!.parents.length === 1 && plan!.genres.get(g)!.parents[0] === into && !plan!.bags.has(g))) return
    if (!change((p) => put(p, g, into, also))) return toast(`${nameOf(into!)} is a part of ${nameOf(g)}, so it can’t hold it.`)
    const say = others(plan!.genres.get(g)!)
    toast(`${nameOf(g)} ${into === null ? 'stands by itself' : `is ${also ? 'also ' : ''}in ${nameOf(into)}`} now.${say ? ` Most people call it a kind of ${say}. It is your music.` : ''}`, { action: { label: 'Undo', run: undo } })
  }

  // ---- hearing
  function hear(songs: Song[], s: Song = songs[0]) {
    if (s) play(s, { startAt: s.start_s, list: fromList(songs) })
  }
  const on = (songs: Song[]) => player.playing && songs.some((s) => s.id === player.track?.id)
  const samples = (b: Bag) => b.covers.slice(0, 12)

  // ---- dragging
  let held = $state<{ key: number; x: number; y: number; name: string } | null>(null)
  let over = $state<string | null>(null)
  let from: { key: number; x: number; y: number; name: string } | null = null
  let dragged = false
  function down(e: PointerEvent, key: number, name: string) {
    if (e.button || (e.target as HTMLElement).closest('.cover, .more')) return
    from = { key, name, x: e.clientX, y: e.clientY }
    dragged = false
  }
  function moved(e: PointerEvent) {
    if (!from) return
    if (!held && Math.hypot(e.clientX - from.x, e.clientY - from.y) < 6) return
    e.preventDefault()
    dragged = true
    held = { ...from, x: e.clientX, y: e.clientY }
    over = (document.elementFromPoint(e.clientX, e.clientY)?.closest('[data-bag]') as HTMLElement | null)?.dataset.bag ?? null
  }
  function up() {
    const [g, to] = [held?.key, over]
    from = held = over = null
    if (g === undefined || to === null) return
    if (to === 'new') change((p) => setBag(p, g, true))
    else move(g, to === 'loose' ? null : Number(to))
  }

  /** Are the bags others than the ones Cratewise starts with? */
  const changed = $derived.by(() => {
    if (!plan || !draft) return false
    const first = draft.levels[draft.level] ?? []
    return first.length > 0 && (plan.bags.size !== first.length || first.some((k) => !plan!.bags.has(k)))
  })
  function leaveOut(b: Bag) {
    const name = shownAs(b.key)
    if (!change((p) => setBag(p, b.key, false))) return
    const at = bagsOf(plan!, b.key)
    toast(`No bag for ${name}. ${at.length ? `Its songs are in ${at.map(shownAs).join(' and ')} now.` : 'Its songs stay in your library.'}`, { action: { label: 'Undo', run: undo } })
  }
  /** The finer genres right below a bag that have enough songs for one of their own. */
  const finer = (b: Bag) => branches(plan!, b).map((x) => x.g).filter((g) => g.direct.length >= 5)

  // ---- menus
  let menu = $state.raw<{ x: number; y: number; items: MenuItem[] } | null>(null)
  let choosing = $state.raw<{ title: string; keys: number[]; pick: (k: number) => void } | null>(null)
  const bagKeys = $derived((view?.bags ?? []).map((b) => b.key))
  function forGenre(e: MouseEvent, g: Genre) {
    if (dragged) return void (dragged = false)
    const at = bagsOf(plan!, g.key)
    const where = bagKeys.filter((k) => !isAbove(plan!, g.key, k))
    menu = {
      ...below(e),
      items: [
        ...(g.examples.length ? [{ label: 'Listen', onclick: () => hear(g.examples) }] : []),
        { label: 'Give it a bag of its own', onclick: () => change((p) => setBag(p, g.key, true)) },
        { label: 'Move to another bag…', onclick: () => (choosing = { title: `Where does ${g.name} go?`, keys: where.filter((k) => !(at.length === 1 && at[0] === k)), pick: (k) => move(g.key, k) }) },
        { label: 'Put it into a second bag too…', disabled: !at.length, onclick: () => (choosing = { title: `Where else does ${g.name} belong?`, keys: where.filter((k) => !at.includes(k)), pick: (k) => move(g.key, k, true) }) },
        ...(at.length > 1 ? at.map((k) => ({ label: `Only in ${nameOf(k)}`, onclick: () => move(g.key, k) })) : []),
        { label: 'Rename…', onclick: () => rename(g.key) },
        ...(at.length ? [{ label: 'Take it out of the bag', onclick: () => move(g.key, null) }] : []),
        ...(g.added ? ['separator' as const, { label: 'Remove', danger: true, onclick: () => change((p) => (p.genres.delete(g.key), p.genres.forEach((x) => (x.parents = x.parents.filter((o) => o !== g.key))))) }] : []),
      ],
    }
  }
  function forBag(e: MouseEvent, b: Bag) {
    const g = plan!.genres.get(b.key)!
    const where = bagKeys.filter((k) => k !== b.key && !isAbove(plan!, b.key, k))
    menu = {
      ...below(e),
      items: [
        { label: 'Rename…', onclick: () => rename(b.key) },
        { label: 'Give each finer genre its own bag', hint: finer(b).slice(0, 3).map((x) => x.name).join(', '), disabled: !finer(b).length, onclick: () => change((p) => finer(b).forEach((x) => setBag(p, x.key, true))) },
        { label: 'Put it into another bag…', disabled: !where.length, onclick: () => (choosing = { title: `Which bag does ${b.name} go into?`, keys: where, pick: (k) => move(b.key, k) }) },
        { label: b.above ? `Back into ${b.above}` : 'No bag of its own', onclick: () => change((p) => setBag(p, b.key, false)) },
        ...(g.parents.length ? [{ label: 'Let it stand by itself', hint: `Not below ${g.parents.map(nameOf).join(', ')}`, onclick: () => change((p) => { p.genres.get(b.key)!.parents = [] }) }] : []),
      ],
    }
  }
  async function rename(key: number) {
    const name = await ask({ title: `Rename ${nameOf(key)}`, text: 'Your name for it. Songs from the files and from Discogs still find it.', action: 'Rename', input: { label: 'Name', value: nameOf(key) } })
    if (!name?.trim() || name.trim() === nameOf(key)) return
    if ([...plan!.genres.values()].some((g) => g.key !== key && same(g.name, name))) return toast(`There is a ${name.trim()} already.`)
    change((p) => { p.genres.get(key)!.name = name.trim() })
  }

  // ---- a new bag
  let making = $state(false)
  let typed = $state('')
  const offers = $derived.by(() => {
    if (!plan || !draft || !making) return []
    const has = (n: string) => n.toLowerCase().includes(typed.trim().toLowerCase())
    const mine = [...plan.genres.values()].filter((g) => !plan!.bags.has(g.key) && has(g.name)).sort((a, b) => b.direct.length - a.direct.length)
    const there = (n: string) => [...plan!.genres.values()].some((g) => same(g.name, n))
    // Without a word typed: the mother genres, so that all of them can be seen.
    const known = draft.names.filter((n) => (typed.trim() ? has(n.name) : n.what) && !there(n.name))
    const have = [...plan.bags].map((k) => plan!.genres.get(k)!).filter((g) => g.mother && has(g.name))
    const first = (x: { mother: boolean }) => Number(!x.mother)
    mine.sort((a, b) => first(a) - first(b))
    return [
      ...have.map((g) => ({ name: g.name, say: 'is a bag already', run: null })),
      ...mine.map((g) => ({ name: g.name, say: g.direct.length ? plural(g.direct.length, 'song') : '', run: () => change((p) => setBag(p, g.key, true)) })),
      ...known.map((n) => ({ name: n.name, say: n.what ? 'no songs yet' : n.in.length ? `a kind of ${n.in.map(nameOf).filter(Boolean).join(' and ')}` : 'known genre', run: () => change((p) => setBag(p, add(p, n.name, n.in, n.what), true)) })),
    ].slice(0, 60)
  })
  const free = $derived(typed.trim() && plan && ![...plan.genres.values()].some((g) => same(g.name, typed)) && !draft?.names.some((n) => same(n.name, typed)) ? typed.trim() : null)
  function make(run: () => void) {
    run()
    making = false
    typed = ''
  }

  // ---- words with two meanings, genres between two bags
  let meant = $state.raw<Meant>(new Map())
  let unused = $state.raw<Map<number, number>>(new Map()) // genres the user doesn't use -> where their songs go
  const between = $derived(
    plan ? [...plan.genres.values()].filter((g) => !plan!.bags.has(g.key) && g.direct.length >= 10).map((g) => ({ g, at: bagsOf(plan!, g.key) })).filter((x) => x.at.length === 2).sort((a, b) => b.g.direct.length - a.g.direct.length).slice(0, 5) : [],
  )
  // Asked once: a genre stays on the page after its answer.
  let asked = $state.raw<{ g: number; at: number[] }[]>([])
  function toWords() {
    const words = new Set(draft!.questions.flatMap((q) => q.choices.map((c) => c.key)))
    asked = between.filter((x) => !words.has(x.g.key)).map((x) => ({ g: x.g.key, at: x.at }))
    if (asked.length || draft!.questions.length) part = 'words'
    else void finish()
  }
  const placeOf = (g: number, at: number[]) => { const now = bagsOf(plan!, g); return now.length === 2 ? 'both' : at.find((k) => k === now[0]) }
  function settle(g: number, at: number[], to: number | 'both') {
    unused = new Map([...unused].filter(([k]) => k !== g))
    change((p) => { p.genres.get(g)!.parents = to === 'both' ? [...at] : [to] })
  }
  /** No such genre: its songs are just the wider one. In that bag alone, or its other place would move along. */
  function drop(g: number, at: number[]) {
    choosing = { title: `No ${nameOf(g)}: what are its songs then?`, keys: at, pick: (k) => { settle(g, at, k); unused = new Map(unused).set(g, k) } }
  }
  /** The bag the songs end up in when a word means this. */
  function landsIn(c: Choice) {
    const from = c.key !== null && plan!.genres.has(c.key) ? [c.key] : c.in
    const bags = [...new Set(from.flatMap((k) => bagsOf(plan!, k)))].map(shownAs)
    return bags.length ? `Goes into ${bags.join(' and ')}` : 'In no bag'
  }
  const mean = (q: Doubt, c: Choice | null) => (meant = new Map(meant).set(q.word, c ? [c.name] : null))

  async function finish() {
    busy = true
    const r = await genreChange(() => api.post<{ bags: number; genres: number; step: number }>('/api/record-bags', { ...toSend(copy(plan!), draft!, meant), same: [...unused] }))
    if (r) {
      const st = await api.get<{ vague: { id: number; songs: number } | null }>('/api/record-bags/status').catch(() => null)
      result = { ...r, vague: st?.vague ?? null }
      part = 'done'
    }
    busy = false
  }
  async function takeBack() {
    if (result && (await undoGenreStep(result.step)) !== undefined) await load()
  }
  async function game() {
    try {
      const { id } = await api.post<{ id: number }>('/api/games', { kind: 'home', genre_id: result!.vague!.id })
      navigate('games', { id: String(id) })
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }
  function keydown(e: KeyboardEvent) {
    // The slider isn't text: Z works there too.
    const text = typing(e) && (e.target as HTMLInputElement).type !== 'range'
    if (part !== 'done' && !overlayOpen() && !text && !e.ctrlKey && !e.metaKey && !e.altKey && e.key.toLowerCase() === 'z') undo()
  }
</script>

<svelte:window onkeydown={keydown} onpointermove={moved} onpointerup={up} onpointercancel={() => (from = held = over = null)} />

<div class={['page', { grabbing: held }]}>
  {#if error || !draft || !plan || !view}
    <PageHeader title="Pack your music" />
    <Loading {error} onretry={load} rows={6} />
  {:else if !draft.nodes.length}
    <PageHeader title="Pack your music" />
    <EmptyState title="No genre names found yet" text="Your files don’t name any genres. Let Cratewise look your songs up first, then there is something to pack.">
      <a class="button primary big" href={href('info')}>Look up my songs</a>
    </EmptyState>
  {:else if part === 'bags'}
    <PageHeader title="Which bags would you pack?" subtitle="The mother genres of your {draft.total.toLocaleString()} songs, with the finer ones inside. Don’t want one? Take it away. Want a finer one at the top? Click it, or drag it to “New bag”. Wider genres like Electronic stay above your bags in the tree.">
      <button class="big" disabled={!before.length} onclick={undo}><Undo2 size={18} /> Undo <kbd>Z</kbd></button>
      <button class="primary big" disabled={busy || !view.bags.length} onclick={toWords}>These are my bags <ArrowRight size={18} /></button>
    </PageHeader>

    {#if noLookup}<p class="hint">Discogs and MusicBrainz haven’t been asked about your songs yet. With them this first guess gets better: <a href={href('info')}>look them up first</a>, or go on and pack again later.</p>{/if}
    <div class="tools">
      {#if draft.levels.length > 1}
        <label class="amount"><span>Fewer bags</span>
          <input type="range" min="0" max={draft.levels.length - 1} value={plan.level < 0 ? draft.level : plan.level} aria-label="How many bags" aria-valuetext={plural(view.bags.length, 'bag')} oninput={(e) => { const n = Number(e.currentTarget.value); change((p) => setLevel(p, draft!, n)) }} />
          <span>More bags</span></label>
      {/if}
      <span class="muted num" aria-live="polite">{plural(view.bags.length, 'bag')}</span>
      {#if changed}<button onclick={() => change((p) => { p.fixed.clear(); setLevel(p, draft!, draft!.level) })}>Back to the mother genres</button>{/if}
    </div>

    <ul class="bags" aria-label="Your bags">
      {#each view.bags as b (b.key)}
        <!-- svelte-ignore a11y_no_noninteractive_element_interactions (the menu does the same) -->
        <li data-bag={b.key} style:--c={hues(b.key)} class={{ over: over === String(b.key) && held?.key !== b.key, held: held?.key === b.key }} aria-label={b.name} onpointerdown={(e) => !(e.target as HTMLElement).closest('.chip') && down(e, b.key, b.name)}>
          <div class="top">
            <div class="cover"><PlayCover name="{b.name}: {plural(samples(b).length, 'example')}" on={on(samples(b))} size={96} onclick={() => hear(samples(b), samples(b).find((s) => s.id === player.track?.id) ?? samples(b)[0])}>
              <span class="four">{#each [0, 1, 2, 3] as i (i)}<Artwork trackId={b.covers[i]?.has_artwork ? b.covers[i].id : null} seed={b.covers[i]?.artist ?? `${b.name}${i}`} size={48} radius="0" />{/each}</span>
            </PlayCover></div>
            <div class="what">
              <h2 title={b.name}>{shownAs(b.key)}</h2>
              <span class="num">{plural(b.songs.size, 'song')}</span>
              {#if b.rest}<span class="muted small">No finer genre known yet, or too few songs for a bag. The games help.</span>
              {:else if b.what}<span class="muted small">{b.what}</span>
              {:else if b.above}<span class="muted small">A kind of {b.above}</span>{/if}
              {#if b.split.length && !b.rest}<span class="muted small">Without {b.split.length > 3 ? `the ${b.split.length} finer bags` : b.split.join(', ')}</span>{/if}
            </div>
            <button class="icon ghost more" aria-label="No bag for {b.name}" title="I don’t want this bag. Its songs stay." onclick={() => leaveOut(b)}><X size={18} /></button>
            <button class="icon ghost more" aria-label="Change the bag {b.name}" title="Change this bag" onclick={(e) => forBag(e, b)}><Ellipsis size={18} /></button>
          </div>
          {#if b.inside.length}
            <div class="tree">
              {#each branches(plan, b).filter((x) => x.finer.length) as x (x.g.key)}<div class="chips">{@render chip(x.g, b.key)}{#each x.finer as g (g.key)}{@render chip(g, b.key, true)}{/each}</div>{/each}
              <div class="chips">{#each branches(plan, b).filter((x) => !x.finer.length) as x (x.g.key)}{@render chip(x.g, b.key)}{/each}</div>
            </div>
          {/if}
        </li>
      {/each}
      <li class={['new', { over: over === 'new' }]} data-bag="new">
        <button onclick={() => (making = true)}><Plus size={20} /> <b>New bag</b><span class="muted small">or drop a genre here</span></button>
      </li>
    </ul>

    {#if view.loose.length || held}
      <section class={['loose', { over: over === 'loose' }]} data-bag="loose" aria-label="In no bag">
        <h2>In no bag <span class="muted small">They stay as they are. Drag them into a bag if you like.</span></h2>
        <div class="chips">{#each view.loose as g (g.key)}{@render chip(g)}{/each}</div>
      </section>
    {/if}
    {#if draft.without || draft.unknown.length || draft.left_out.length}
      <p class="muted small foot">
        {#if draft.without}{plural(draft.without, 'song')} without a genre: the games help with those.{/if}
        {#if draft.left_out.length}Left out, because it isn’t a genre: {draft.left_out.slice(0, 5).map((w) => w.name).join(', ')}.{/if}
        {#if draft.unknown.length}Not known to Cratewise: {draft.unknown.slice(0, 5).map((w) => w.name).join(', ')}{draft.unknown.length > 5 ? ' and more' : ''}, under <a href={href('genres', { tab: 'unmapped' })}>Unknown names</a>.{/if}
      </p>
    {/if}
  {:else if part === 'words'}
    <PageHeader title="Where do these go?" subtitle="Your answer counts for all songs with that word. Listen to a few of yours and choose. Not sure? Leave it as it is.">
      <button class="big" onclick={() => (part = 'bags')}><ArrowLeft size={18} /> Back to the bags</button>
      <button class="primary big" disabled={busy} onclick={finish}>{busy ? 'Packing…' : 'Make this my genre tree'} <Check size={18} /></button>
    </PageHeader>
    {#if asked.length}<h2 class="kind">Genres between two of your bags</h2>{/if}
    <ul class="asks">
      {#each asked as x (x.g)}
        <li>
          {@render listen(plan.genres.get(x.g)!.examples)}
          <div class="ask">
            <h2>{nameOf(x.g)} <span class="muted small num">{plural(plan.genres.get(x.g)!.direct.length, 'song')}</span></h2>
            <div class="picks" role="radiogroup" aria-label="Where {nameOf(x.g)} goes">
              {#each [['both', 'In both', `You find it when you filter by ${x.at.map(nameOf).join(' or ')}`], ...x.at.map((k) => [k, `Only in ${nameOf(k)}`, `Not when you filter by ${x.at.filter((o) => o !== k).map(nameOf).join(' or ')}`])] as [k, label, say] (k)}
                {@const on = !unused.has(x.g) && placeOf(x.g, x.at) === k}
                <button role="radio" aria-checked={on} class={{ on }} onclick={() => settle(x.g, x.at, k as number | 'both')}><b>{label}</b><span class="muted small">{say}</span></button>
              {/each}
              <button role="radio" aria-checked={unused.has(x.g)} class={{ on: unused.has(x.g) }} onclick={() => drop(x.g, x.at)}><b>I don’t use this genre</b><span class="muted small">{unused.has(x.g) ? `Its songs are just ${nameOf(unused.get(x.g)!)}` : 'Its songs become part of another'}</span></button>
            </div>
          </div>
        </li>
      {/each}
    </ul>
    {#if draft.questions.length}<h2 class="kind">Words with two meanings</h2>{/if}
    <ul class="asks">
      {#each draft.questions as q (q.word)}
        <li>
          {@render listen(q.examples)}
          <div class="ask">
            <h2>{q.word} <span class="muted small num">{plural(q.songs, 'song')}</span></h2>
            <div class="picks" role="radiogroup" aria-label="What {q.word} means">
              {#each q.choices as c (c.name)}
                <button role="radio" aria-checked={meant.get(q.word)?.[0] === c.name} class={{ on: meant.get(q.word)?.[0] === c.name }} onclick={() => mean(q, c)}><b>{c.name}</b><span class="muted small">{c.what}</span><span class="small">{landsIn(c)}</span></button>
              {/each}
              <button role="radio" aria-checked={!meant.get(q.word)} class={{ on: !meant.get(q.word) }} onclick={() => mean(q, null)}><b>It depends on the song</b><span class="muted small">Leave it as it is{q.now.length ? `: ${q.now.map(nameOf).filter(Boolean).join(' or ')}` : ''}</span></button>
            </div>
          </div>
        </li>
      {/each}
    </ul>
  {:else if result}
    <section class="done">
      <h1>Your music is packed</h1>
      <p>{plural(result.bags, 'bag')}, {plural(result.genres, 'genre')}. This is your genre tree now, and the maps wear the colours of your bags. New songs find their place by themselves where they can.</p>
      <div class="acts">
        {#if result.vague && result.vague.songs >= 10}<button class="primary big" onclick={game}>Sort the {result.vague.songs.toLocaleString()} songs that are only “{nameOf(result.vague.id)}” <ArrowRight size={18} /></button>{/if}
        <a class={['button', 'big', { primary: !(result.vague && result.vague.songs >= 10) }]} href={href('genres', { view: 'glow' })}>See the map</a>
        <button class="big ghost" onclick={takeBack}><Undo2 size={18} /> Undo it all</button>
      </div>
    </section>
  {/if}
</div>

{#snippet chip(g: Genre, here?: number, finer = false)}
  {@const also = plan && here !== undefined ? bagsOf(plan, g.key).filter((k) => k !== here).map(shownAs) : []}
  <button class={['chip', { finer, held: held?.key === g.key }]} aria-haspopup="menu" title="{g.name}: {plural(g.direct.length, 'song')}. Drag it, or click for more." onpointerdown={(e) => down(e, g.key, g.name)} onclick={(e) => forGenre(e, g)}>{g.name} {#if g.direct.length}<span class="num">{g.direct.length.toLocaleString()}</span>{:else}<Pencil size={13} />{/if}{#if also.length}<span class="also">also in {also.join(' and ')}</span>{/if}</button>
{/snippet}
{#snippet listen(songs: Song[])}
  <div class="row">{#each songs.slice(0, 4) as s (s.id)}<PlayCover trackId={s.has_artwork ? s.id : null} seed={s.artist} size={64} name={s.title} on={player.track?.id === s.id && player.playing} onclick={() => hear(songs, s)} />{/each}</div>
{/snippet}

{#if held}<div class="drag" style:left="{held.x}px" style:top="{held.y}px" aria-hidden="true">{held.name}</div>{/if}
{#if menu}<Menu {...menu} onclose={() => (menu = null)} />{/if}
{#if choosing}
  <Dialog title={choosing.title} onclose={() => (choosing = null)}>
    <div class="list">{#each choosing.keys as k (k)}<button onclick={() => { const c = choosing!; choosing = null; c.pick(k) }}>{nameOf(k)}</button>{:else}<p class="muted">There is no other bag yet.</p>{/each}</div>
  </Dialog>
{/if}
{#if making}
  <Dialog title="New bag" onclose={() => { making = false; typed = '' }}>
    <input data-autofocus placeholder="A genre, or a name of your own" aria-label="Name of the bag" bind:value={typed} onkeydown={(e) => { if (e.key === 'Enter' && (offers.some((x) => x.run) || free)) { e.preventDefault(); const o = offers.find((x) => same(x.name, typed)) ?? (free ? null : offers.find((x) => x.run)); if (o && !o.run) return; make(o?.run ?? (() => change((p) => setBag(p, add(p, free!, []), true)))) } }} />
    <div class="list">
      {#if free}<button onclick={() => make(() => change((p) => setBag(p, add(p, free!, []), true)))}><b>“{free}”</b> <span class="muted small">your own name</span></button>{/if}
      {#each offers as o (o.name)}<button disabled={!o.run} onclick={() => o.run && make(o.run)}>{o.name} <span class="muted small">{o.say}</span></button>{/each}
    </div>
  </Dialog>
{/if}

<style>
  .small { font-size: var(--t-2); }
  .grabbing { cursor: grabbing; user-select: none; }
  .hint { margin: 0 0 var(--s-6); max-width: 90ch; }
  .tools {
    display: flex;
    align-items: center;
    gap: var(--s-6);
    margin-bottom: var(--s-6);
  }
  .amount {
    display: flex;
    align-items: center;
    gap: var(--s-5);
  }
  .amount input {
    width: 260px;
    accent-color: var(--accent);
  }
  .bags {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
    gap: var(--s-6);
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .bags li {
    display: grid;
    align-content: start;
    gap: var(--s-5);
    padding: var(--s-5);
    border-radius: var(--radius-lg);
    background: var(--surface);
    box-shadow: inset 0 3px 0 var(--c, transparent);
    cursor: grab;
    animation: cw-fade-in var(--slow) var(--ease);
    transition: background var(--fast) var(--ease);
  }
  .bags li.over,
  .loose.over {
    background: var(--accent-row);
    outline: 2px solid var(--accent);
  }
  li.held,
  .chip.held { opacity: 0.4; }
  .top {
    display: flex;
    gap: var(--s-5);
  }
  .four {
    display: grid;
    grid-template-columns: 48px 48px;
    overflow: hidden;
    border-radius: var(--radius);
  }
  .what {
    display: grid;
    align-content: center;
    flex: 1;
    gap: var(--s-1);
    min-width: 0;
  }
  h2 {
    margin: 0;
    font-size: var(--t-4);
    overflow-wrap: anywhere;
  }
  .chips {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-3);
  }
  .chip {
    gap: var(--s-3);
    padding: 0 var(--s-5);
    border-radius: var(--r-full);
    background: var(--surface-3);
    cursor: grab;
    touch-action: none;
  }
  .tree { display: grid; gap: var(--s-4); }
  .tree .chips:empty { display: none; }
  input[data-autofocus] { width: 100%; }
  .chip.finer { background: none; border: 1px solid var(--border-strong); }
  .chip .also { color: var(--muted); font-size: var(--t-2); font-weight: 400; }
  .chip .num { color: var(--muted); font-size: var(--t-2); }
  .bags .new { padding: 0; cursor: default; box-shadow: none; background: none; border: 1px dashed var(--border-strong); }
  .new button {
    display: grid;
    place-items: center;
    align-content: center;
    gap: var(--s-2);
    min-height: 130px;
    width: 100%;
    background: none;
  }
  .loose {
    margin-top: var(--s-7);
    padding: var(--s-5);
    border-radius: var(--radius-lg);
    border: 1px solid var(--border);
  }
  .loose h2 { margin-bottom: var(--s-5); }
  .foot { margin-top: var(--s-6); max-width: 100ch; }
  .kind {
    margin: var(--s-7) 0 var(--s-5);
  }
  .asks {
    display: grid;
    gap: var(--s-6);
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .asks li {
    display: flex;
    align-items: center;
    gap: var(--s-7);
    padding: var(--s-6);
    border-radius: var(--radius-lg);
    background: var(--surface);
  }
  .row { display: flex; gap: var(--s-4); width: 280px; }
  .ask { flex: 1; min-width: 0; }
  .picks {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-4);
    margin-top: var(--s-4);
  }
  .picks button {
    display: grid;
    justify-items: start;
    align-content: center;
    gap: var(--s-1);
    padding: var(--s-4) var(--s-5);
    text-align: left;
    white-space: normal;
    max-width: 30ch;
  }
  .picks .on {
    background: var(--accent-row);
    box-shadow: inset 0 0 0 2px var(--accent);
  }
  .done {
    max-width: 68ch;
    margin: var(--s-9) auto;
  }
  .done h1 { font-size: var(--t-6); margin: 0 0 var(--s-5); }
  .done p { font-size: var(--t-4); color: var(--muted); }
  .acts {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-5);
    margin-top: var(--s-7);
  }
  .drag {
    position: fixed;
    z-index: 60;
    padding: var(--s-4) var(--s-5);
    border-radius: var(--r-full);
    background: var(--accent);
    color: var(--accent-text);
    font-weight: 600;
    transform: translate(-50%, -120%);
    pointer-events: none;
  }
  .list {
    display: grid;
    gap: var(--s-2);
    max-height: 320px;
    margin-top: var(--s-5);
    overflow-y: auto;
  }
  .list button { justify-content: space-between; gap: var(--s-5); }
</style>
