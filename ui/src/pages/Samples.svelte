<script lang="ts">
  // All samples by sound (D-099): a map to wander through by ear, and the same as a list.
  import { AudioWaveform, Blend, Copy, FolderCog, FolderOpen, GripVertical, Orbit, Play, Square, X } from '@lucide/svelte'
  import { onMount, tick, untrack } from 'svelte'
  import { api, errorText } from '../lib/api'
  import { dragFile, inDesktopApp } from '../lib/desktop'
  import { count, num, plural } from '../lib/format'
  import { ACTIVE, eta, jobState, whenJobFinishes } from '../lib/jobs.svelte'
  import type { Song } from '../lib/reference.svelte'
  import { replaceParams, route } from '../lib/router.svelte'
  import { hear, heard, heardAt, hush, KIND_NAMES, kindColor, kindName, lengthText, loadSamples, places, samples, tuned, wave, type Sample } from '../lib/samples.svelte'
  import { toast } from '../lib/toast.svelte'
  import { ROW, typing, ui } from '../lib/ui.svelte'
  import Galaxy from '../components/charts/Galaxy.svelte'
  import Dialog from '../components/Dialog.svelte'
  import EmptyState from '../components/EmptyState.svelte'
  import Loading from '../components/Loading.svelte'
  import SampleFolders from '../components/SampleFolders.svelte'
  import Select from '../components/Select.svelte'
  import SongPicker from '../components/SongPicker.svelte'

  const HOVER_MS = 70
  const POINTING = 'cratewise.samples.pointing'
  let folders = $state(false)
  let pointing = $state(localStorage.getItem(POINTING) !== 'no')
  $effect(() => localStorage.setItem(POINTING, pointing ? 'yes' : 'no'))
  onMount(() => {
    void loadSamples()
    const off = whenJobFinishes((j) => j.kind === 'samples' && void loadSamples())
    return () => {
      off()
      clearTimeout(waiting)
      hush()
    }
  })
  const all = $derived(samples.now.items)
  const byId = $derived(new Map(all.map((s) => [s.id, s])))
  /** Instead of the whole list: the ones that sound like this one, the closest first. */
  let like = $state.raw<{ title: string; name: string; ids: number[]; hint?: string; why?: Map<number, string> } | null>(null)
  const job = $derived(jobState.jobs.find((j) => j.kind === 'samples' && ACTIVE.includes(j.status)))

  // ---- what is asked for (in the address, so that Back works)
  const p = $derived(route.params)
  const kind = $derived(p.get('kind') ?? '')
  const length = $derived(p.get('length') ?? '')
  const find = $derived(p.get('q') ?? '')
  function want(changes: Record<string, string>) {
    const next = new URLSearchParams(p)
    for (const [k, v] of Object.entries(changes)) if (v) next.set(k, v)
    else next.delete(k)
    replaceParams(next)
  }
  const fits = $derived.by(() => {
    const words = find.toLowerCase().normalize('NFC').split(/\s+/).filter(Boolean)
    return (s: Sample) =>
      (length === '' || (length === 'loop') === !!s.loop) &&
      words.every((w) => `${s.name} ${s.pack} ${kindName(s.kind)} ${tuned(s)}`.toLowerCase().normalize('NFC').includes(w))
  })
  const some = $derived((like?.why ? like.ids.map((id) => byId.get(id)).filter((s) => s !== undefined) : all).filter(fits))
  const counts = $derived.by(() => {
    const out = new Map<string, number>()
    for (const s of some) out.set(s.kind ?? 'unsure', (out.get(s.kind ?? 'unsure') ?? 0) + 1)
    return out
  })
  const twins = $derived(some.filter((s) => s.twin !== null).length)
  const list = $derived.by(() => {
    if (like) return like.ids.map((id) => byId.get(id)).filter((s) => s !== undefined && (!like!.why || (fits(s) && (!kind || (s.kind ?? 'unsure') === kind)))) as Sample[]
    if (kind === 'twins') return some.filter((s) => s.twin !== null).sort((a, b) => a.twin! - b.twin! || a.id - b.id)
    return kind ? some.filter((s) => (s.kind ?? 'unsure') === kind) : some
  })
  const shown = $derived(!like && list.length === all.length ? null : new Set(list.map((s) => s.id)))

  // ---- one sample
  let chosen = $state<number | null>(null)
  const one = $derived(chosen === null ? undefined : byId.get(chosen))
  let waiting = 0
  function point(s: Sample) {
    clearTimeout(waiting)
    if (pointing) waiting = window.setTimeout(() => void hear(s.id), HOVER_MS)
  }
  function choose(s: Sample) {
    clearTimeout(waiting)
    chosen = s.id
    void hear(s.id)
    void show()
  }
  const playing = $derived(!!one && heard.playing && heard.id === one.id)
  async function alike(s: Sample) {
    try {
      const ids = await api.get<number[]>(`/api/samples/${s.id}/alike`)
      await instead({ title: 'Sounds like', name: s.name, ids: [s.id, ...ids] })
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }
  async function instead(l: NonNullable<typeof like>) {
    like = l
    chosen = l.ids[0]
    await tick()
    scroller?.scrollTo({ top: 0 })
  }
  // A kick like in a song: what all its beats have in common, against every kick.
  const CLOSE = 0.85
  let picking = $state<'kick' | 'fits' | null>(null)
  let song = $state<string | null>(null) // the one that is being listened to
  async function fitsTo(s: Song) {
    picking = null
    song = s.title
    try {
      const r = await api.post<{ bpm: number | null; key: string | null; items: { id: number; why: string }[] }>('/api/samples/fits', s.source)
      if (!r.items.length) toast(`Nothing with a fitting tempo or note for ${s.title}.`, { tone: 'info' })
      else {
        want({ kind: '', length: '', q: '' })
        await tick()
        await instead({
          title: 'Fits', name: s.title, ids: r.items.map((i) => i.id), why: new Map(r.items.map((i) => [i.id, i.why])),
          hint: `${[r.bpm ? `${num(r.bpm, 1)} BPM` : '', r.key ?? ''].filter(Boolean).join(', ')}. Drum hits without a note fit any song, so they aren't here.`,
        })
        chosen = null
      }
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
    song = null
  }
  async function kickOf(s: Song) {
    picking = null
    song = s.title
    try {
      const r = await api.post<{ clear: boolean; items: { id: number; match: number }[] }>('/api/samples/kicks', s.source)
      if (!r.clear) toast(`${s.title} has no clear kick on every beat, so there is nothing to compare.`, { tone: 'info' })
      else if (!r.items.length) toast('There are no kicks among your samples yet.', { tone: 'info' })
      else {
        await instead({ title: 'Kicks like in', name: s.title, ids: r.items.map((i) => i.id), hint: r.items[0].match < CLOSE ? 'None is very close. These are the nearest.' : undefined })
        void hear(r.items[0].id)
      }
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
    song = null
  }
  function back() {
    like = null
    void show()
  }
  async function setKind(s: Sample, to: string) {
    const before = s.kind_from === 'user' ? s.kind : null
    const save = async (k: string | null) => {
      await api.post('/api/samples/kind', { ids: [s.id], kind: k })
      await loadSamples()
    }
    try {
      await save(to === 'name' ? null : to)
      toast(to === 'name' ? 'Back to what the name says.' : `${s.name}: ${kindName(to)}.`, {
        action: { label: 'Undo', run: () => void save(before).catch((e) => toast(errorText(e), { tone: 'error' })) },
      })
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }
  async function reveal(s: Sample) {
    try {
      await api.post(`/api/samples/${s.id}/reveal`)
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }
  /** Only the desktop app can hand a file to another program. */
  function drag(e: DragEvent, s: Sample) {
    e.preventDefault()
    api.get<{ path: string }>(`/api/samples/${s.id}/file`).then((r) => dragFile(r.path)).catch((err) => toast(typeof err === 'string' ? err : errorText(err), { tone: 'error' }))
  }
  const kinds = $derived(Object.keys(KIND_NAMES).map((k) => ({ value: k, label: kindName(k) })))

  // ---- the list draws only what can be seen
  let scroller = $state<HTMLDivElement>()
  let top = $state(0)
  let tall = $state(600)
  const row = $derived(ROW[ui.density])
  const first = $derived(Math.max(0, Math.floor(top / row) - 6))
  const rows = $derived(list.slice(first, first + Math.ceil(tall / row) + 12))
  const at = $derived(chosen === null ? -1 : list.findIndex((s) => s.id === chosen))
  async function show() {
    await tick()
    if (!scroller || at < 0) return
    if (at * row < scroller.scrollTop) scroller.scrollTop = at * row
    else if ((at + 1) * row > scroller.scrollTop + tall) scroller.scrollTop = (at + 1) * row - tall
  }
  $effect(() => {
    void [kind, length, find]
    untrack(() => {
      if (!like?.why) like = null // what fits a song can be narrowed down
      scroller?.scrollTo({ top: 0 })
    })
  })
  function key(e: KeyboardEvent) {
    const page = Math.max(1, Math.floor(tall / row) - 1)
    const to = { ArrowDown: at + 1, ArrowUp: at - 1, PageDown: at + page, PageUp: at - page, Home: 0, End: list.length - 1 }[e.key]
    if (to !== undefined && list.length) {
      e.preventDefault()
      choose(list[Math.max(0, Math.min(list.length - 1, to))])
    } else if (e.key === 'Enter' && one) {
      e.preventDefault()
      void hear(one.id)
    }
  }
  function keys(e: KeyboardEvent) {
    if (typing(e) || folders || picking || (e.target as HTMLElement).closest('button, a')) return
    if (e.key === ' ' && one) {
      e.preventDefault()
      e.stopPropagation()
      if (playing) hush()
      else void hear(one.id)
    } else if (e.key === 'Escape' && like) back()
  }

  // ---- how far it is, in its waveform
  let far = $state(0)
  $effect(() => {
    if (!heard.playing) return void (far = 0)
    let frame = requestAnimationFrame(function step() {
      far = heardAt()
      frame = requestAnimationFrame(step)
    })
    return () => cancelAnimationFrame(frame)
  })
</script>

<svelte:window onkeydowncapture={keys} />

{#snippet chip(value: string, name: string, n: number)}
  <button class="chip" aria-pressed={kind === value} onclick={() => want({ kind: kind === value ? '' : value })}>
    {#if value && value !== 'twins'}<i style:background={kindColor(value === 'unsure' ? null : value)}></i>{/if}{name} <span class="num">{count(n)}</span>
  </button>
{/snippet}

<div class="samples">
  <header>
    <h1>Samples</h1>
    {#if all.length}
      <input type="search" class="find" placeholder="Name, pack or note" aria-label="Find samples" value={find} oninput={(e) => want({ q: e.currentTarget.value })} />
      <div class="seg" role="group" aria-label="Length">
        {#each [['', 'All'], ['shot', 'Single hits'], ['loop', 'Loops']] as [v, t] (v)}<button aria-pressed={length === v} onclick={() => want({ length: v })}>{t}</button>{/each}
      </div>
      <label class="listen"><input type="checkbox" bind:checked={pointing} /> Play what I point at</label>
      <button class="right" disabled={song !== null} onclick={() => (picking = 'fits')}><Blend size={16} /> {song === null ? 'What fits a song…' : 'Listening to the song…'}</button>
      <button disabled={song !== null} onclick={() => (picking = 'kick')}><AudioWaveform size={16} /> A kick like in a song…</button>
      <button onclick={() => (folders = true)}><FolderCog size={16} /> Folders</button>
    {/if}
  </header>

  {#if job}
    <div class="reading" role="status">
      <span>{job.total ? `Listening to your samples: ${count(job.done)} of ${count(job.total)}` : 'Looking for samples…'} {eta(job)}</span>
      <progress max={job.total || 1} value={job.total ? job.done : undefined} aria-label="Samples read"></progress>
    </div>
  {/if}

  {#if samples.now.error || !samples.now.loaded}
    <Loading error={samples.now.error} onretry={() => void loadSamples()} />
  {:else if !all.length && !job}
    <div class="start">
      <EmptyState icon={Orbit} title="Find sounds by ear, not by file name" text={places.folders.length ? 'There are no sounds in these folders.' : 'Cratewise listens to your samples and lays them out so that alike sounds lie together. It only reads the files.'} />
      <SampleFolders />
    </div>
  {:else if all.length}
    <div class="chips" role="group" aria-label="Kind">
      {@render chip('', 'All', some.length)}
      {#each Object.keys(KIND_NAMES) as k (k)}{#if counts.get(k) || kind === k}{@render chip(k, KIND_NAMES[k], counts.get(k) ?? 0)}{/if}{/each}
      {#if counts.get('unsure') || kind === 'unsure'}{@render chip('unsure', 'Not sure', counts.get('unsure') ?? 0)}{/if}
      {#if twins || kind === 'twins'}{@render chip('twins', 'Same sound twice', twins)}{/if}
    </div>
    <div class="both">
      <Galaxy items={all} {shown} {chosen} near={like && !like.why ? like.ids.slice(1) : []} onpoint={point} onchoose={choose} />
      <div class="side">
        {#if one}
          <section class="one" aria-label="Chosen sample">
            <div class="head">
              <button class="primary icon" aria-label={playing ? 'Stop' : 'Play'} onclick={() => (playing ? hush() : void hear(one.id))}>{#if playing}<Square size={18} />{:else}<Play size={18} />{/if}</button>
              <div class="what"><strong title={one.name}>{one.name}</strong><span class="muted" title={one.pack}>{one.pack}</span></div>
            </div>
            {#if inDesktopApp}
              <!-- svelte-ignore a11y_no_static_element_interactions -->
              <div class="grip" draggable="true" ondragstart={(e) => drag(e, one)}><GripVertical size={16} /> Drag into Ableton, from here or from the list</div>
            {/if}
            <svg class="wave" viewBox="0 0 160 40" preserveAspectRatio="none" aria-hidden="true">
              {#if wave.now?.id === one.id}{#each wave.now.peaks as v, i (i)}<rect x={i} y={20 - v * 19} width="0.7" height={Math.max(0.6, v * 38)} class={{ past: playing && i / wave.now.peaks.length < far }} />{/each}{/if}
            </svg>
            {#if heard.error && heard.id === one.id}<p class="tone-bad" role="alert">{heard.error}</p>{/if}
            <div class="facts">
              <Select label="Kind" value={(one.kind ?? '') as string} placeholder="Not sure" options={one.kind_from === 'user' ? [...kinds, { value: 'name', label: 'What the name says' }] : kinds} onchange={(v) => void setKind(one, v)} />
              <span class="muted">{[one.kind_from === 'sound' ? 'by its sound' : '', lengthText(one.seconds), tuned(one)].filter(Boolean).join(' · ')}</span>
            </div>
            <div class="do">
              <button class="more" onclick={() => void alike(one)}><Orbit size={16} /> More like this</button>
              <button onclick={() => void reveal(one)}><FolderOpen size={16} /> Show in folder</button>
            </div>
          </section>
        {/if}
        <div class="over">
          {#if like}
            <span class="what">{like.title} <strong>{like.name}</strong>{#if like.hint}<small class="muted">{like.hint}</small>{/if}</span>
            <button class="icon" aria-label="Back to all" title="Back to all" onclick={back}><X size={18} /></button>
          {:else}
            <span class="muted">{plural(list.length, 'sample')}</span>
          {/if}
        </div>
        <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
        <div
          class="list"
          role="listbox"
          aria-label="Samples"
          tabindex="0"
          aria-activedescendant={at >= first && at < first + rows.length ? `sample-${chosen}` : undefined}
          bind:this={scroller}
          bind:clientHeight={tall}
          onscroll={() => (top = scroller!.scrollTop)}
          onkeydown={key}
        >
          <div role="presentation" style:height="{list.length * row}px">
            <div role="presentation" style:transform="translateY({first * row}px)">
              {#each rows as s, i (s.id)}
                <!-- svelte-ignore a11y_click_events_have_key_events -->
                <div class={['row', { on: s.id === chosen, sounding: heard.playing && heard.id === s.id }]} id="sample-{s.id}" role="option" tabindex="-1" aria-selected={s.id === chosen} aria-setsize={list.length} aria-posinset={first + i + 1} draggable={inDesktopApp} ondragstart={(e) => drag(e, s)} onclick={() => choose(s)}>
                  <i style:background={kindColor(s.kind)}></i>
                  <span class="name" title={s.name}>{s.name}</span>
                  {#if s.twin !== null}<Copy size={14} aria-label="Same sound twice" />{/if}
                  <span class="muted num">{like?.why?.get(s.id) ?? (tuned(s) || kindName(s.kind))}</span>
                  <span class="muted num len">{lengthText(s.seconds)}</span>
                </div>
              {/each}
            </div>
          </div>
          {#if !list.length}<p class="none muted">No sample fits. <button class="link" onclick={() => want({ q: '', kind: '', length: '' })}>Show all</button></p>{/if}
        </div>
      </div>
    </div>
  {/if}
</div>

{#if picking}<SongPicker title={picking === 'kick' ? "Which song's kick?" : 'What should the samples fit?'} start={picking === 'kick' ? 'library' : 'file'} onpick={(s) => void (picking === 'kick' ? kickOf(s) : fitsTo(s))} onclose={() => (picking = null)} />{/if}
{#if folders}
  <Dialog title="Sample folders" width="40rem" onclose={() => (folders = false)}>
    <SampleFolders onread={() => (folders = false)} />
  </Dialog>
{/if}

<style>
  .samples {
    display: flex;
    flex-direction: column;
    gap: var(--s-5);
    height: 100%;
    min-height: 0;
    padding: var(--s-6) var(--s-7);
  }
  header {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-5);
  }
  h1 {
    margin: 0;
  }
  .find {
    width: 16rem;
  }
  .listen {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    min-height: var(--control);
  }
  .right {
    margin-left: auto;
  }
  .reading {
    display: grid;
    gap: var(--s-3);
  }
  .reading progress {
    width: 100%;
  }
  .start {
    width: min(40rem, 100%);
    margin: 0 auto;
  }
  .chips {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-3);
  }
  .chip {
    display: flex;
    align-items: center;
    gap: var(--s-3);
  }
  .chip[aria-pressed='true'] {
    background: var(--accent-soft);
    border-color: var(--accent);
  }
  .chip span {
    color: var(--muted);
  }
  i {
    flex: none;
    width: var(--s-4);
    height: var(--s-4);
    border-radius: var(--r-full);
  }
  .both {
    flex: 1;
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(20rem, 26rem);
    gap: var(--s-6);
    min-height: 26rem;
  }
  .side {
    display: flex;
    flex-direction: column;
    min-width: 0;
    min-height: 0;
  }
  .one {
    display: grid;
    gap: var(--s-4);
    padding-bottom: var(--s-5);
    border-bottom: 1px solid var(--border);
  }
  .head,
  .facts,
  .do,
  .over {
    display: flex;
    align-items: center;
    gap: var(--s-4);
  }
  .what {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .over small {
    display: block;
    white-space: normal;
    font-size: var(--t-2);
  }
  .head .what > * {
    display: block;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .head button {
    background: var(--accent);
    color: var(--accent-text);
  }
  .grip {
    display: flex;
    align-items: center;
    gap: var(--s-3);
    min-height: var(--control);
    padding: 0 var(--s-4);
    border: 1px dashed var(--border-strong);
    border-radius: var(--radius);
    color: var(--muted);
    cursor: grab;
  }
  .wave {
    width: 100%;
    height: var(--s-9);
    fill: var(--chart-now);
  }
  .wave .past {
    fill: var(--accent);
  }
  .one p {
    margin: 0;
  }
  .more {
    flex: 1;
    justify-content: center;
  }
  .over {
    min-height: var(--control-l);
  }
  .list {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
  }
  .row {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    height: var(--row);
    padding: 0 var(--s-4);
    border-radius: var(--radius);
    cursor: pointer;
  }
  .row:hover {
    background: var(--surface-2);
  }
  .row.on {
    background: var(--accent-row);
  }
  .row.sounding .name {
    color: var(--accent);
  }
  .row.on .name {
    color: var(--text); /* green on the green of the chosen row is too faint */
    font-weight: 600;
  }
  .row .name {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .row .muted {
    font-size: var(--t-2);
    white-space: nowrap;
  }
  .len {
    min-width: 3.2rem;
    text-align: right;
  }
  .none {
    padding: var(--s-6) var(--s-4);
  }
</style>
