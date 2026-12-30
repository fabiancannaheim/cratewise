<script lang="ts">
  // Playlists, cues and beat grids from the file Rekordbox exports (M40, D-148): choose it, see what
  // it would bring, decide, and take it all back with one click.
  import { ArrowLeft, FolderOpen, Undo2 } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { SvelteSet } from 'svelte/reactivity'
  import { api, errorText, type Job } from '../lib/api'
  import { loadCounts } from '../lib/cues.svelte'
  import { count } from '../lib/format'
  import { whenJobDone } from '../lib/jobs.svelte'
  import { play, player, toggle, type Playing } from '../lib/player.svelte'
  import { toast } from '../lib/toast.svelte'
  import Loading from './Loading.svelte'
  import PageHeader from './PageHeader.svelte'
  import PlayCover from './PlayCover.svelte'

  type List = { name: string; songs: number; found: number; state: 'new' | 'same' | 'name' }
  type Both = { song: Playing; mine: number; theirs: number }
  type Plan = {
    token: string; songs: number; found: number
    missing: string[]; missing_count: number; unsure: string[]; unsure_count: number
    playlists: List[]; cues: number; other_cues: Both[]
    grids: number; changing: number; kept_grids: number
  }
  type Done = { id?: number; at?: string; playlists: number; cues: number; grids: number; again?: number[] }

  let { onback, onchange }: { onback: (done: boolean) => void; onchange: () => void } = $props()

  const FEW = 50
  let plan = $state.raw<Plan | null>(null)
  let done = $state.raw<Done | null>(null)
  let last = $state.raw<Done | null>(null)
  let busy = $state<'' | 'read' | 'import' | 'undo'>('')
  let why = $state('')
  let input: HTMLInputElement
  const lists = new SvelteSet<number>()
  const theirs = new SvelteSet<number>()
  let cues = $state(true)
  let grids = $state(true)
  let all = $state(false)

  const n = (x: number, one: string, more = `${one}s`) => `${count(x)} ${x === 1 ? one : more}`
  const usable = (p: List) => p.found > 0 && p.state !== 'same'
  const ready = $derived(plan ? plan.playlists.flatMap((p, i) => (usable(p) ? [i] : [])) : [])
  const ids = $derived(plan?.other_cues.map((o) => o.song.id) ?? [])
  const nothing = $derived(!lists.size && !theirs.size && !(cues && plan?.cues) && !(grids && plan?.grids))
  const what = (d: Done) =>
    [d.playlists && n(d.playlists, 'playlist'), d.cues && `cues for ${n(d.cues, 'song')}`, d.grids && `beat grids for ${n(d.grids, 'song')}`].filter(Boolean).join(', ')

  onMount(async () => {
    try {
      last = await api.get<Done | null>('/api/rekordbox/last')
    } catch {
      /* only the undo of an earlier import is missing then */
    }
  })

  async function job<T>(path: string, body: unknown): Promise<T | null> {
    try {
      const id = (await api.send<{ job_id: number }>(path, body as File)).job_id
      const j = await new Promise<Job>((ok) => whenJobDone(id, ok))
      const got = j.result as (T & { why?: string }) | null
      if (got && !got.why) return got
      why = got?.why ?? j.message ?? 'That did not work.'
    } catch (e) {
      why = errorText(e)
    }
    return null
  }

  async function chosen() {
    const file = input.files?.[0]
    input.value = '' // the same file can be chosen again
    if (!file) return
    busy = 'read'
    why = ''
    plan = done = null
    plan = await job<Plan>('/api/rekordbox/open', file)
    lists.clear()
    theirs.clear()
    for (const i of ready) lists.add(i)
    cues = grids = true
    all = false
    busy = ''
  }

  async function bring() {
    if (!plan) return
    busy = 'import'
    why = ''
    measuring = false
    done = await job<Done>('/api/rekordbox/import', { token: plan.token, playlists: [...lists], cues, grids, replace: [...theirs] })
    busy = ''
    if (!done) return
    plan = null
    last = done
    onchange()
    void loadCounts()
  }

  let measuring = $state(false)
  async function measure() {
    if (!done?.again) return
    measuring = true
    try {
      await api.post('/api/jobs', { kind: 'analyze', params: { parts: true, track_ids: done.again } })
      toast('Measuring in the background. You can go on working.')
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
      measuring = false
    }
  }

  async function undo() {
    if (!last?.id) return
    busy = 'undo'
    try {
      const { kept } = await api.post<{ kept: number }>(`/api/rekordbox/undo/${last.id}`)
      toast(kept ? `Taken back. ${n(kept, 'thing')} you changed since then ${kept === 1 ? 'stays' : 'stay'}.` : 'Taken back.')
      done = last = null
      last = await api.get<Done | null>('/api/rekordbox/last')
      onchange()
      void loadCounts()
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
    busy = ''
  }

  const flip = (set: SvelteSet<number>, x: number) => void (set.has(x) ? set.delete(x) : set.add(x))
  const every = (set: SvelteSet<number>, xs: number[]) => {
    const full = xs.every((x) => set.has(x))
    for (const x of xs) if (full) set.delete(x)
      else set.add(x)
  }
  const hear = (s: Playing) => (player.track?.id === s.id ? toggle() : play(s))
</script>

<button class="ghost back" onclick={() => onback(false)}><ArrowLeft size={14} /> Import playlists</button>
<PageHeader title="Import from Rekordbox" subtitle="Your playlists, cue points, loops and beat grids. Nothing is changed in Rekordbox." />
<input type="file" accept=".xml,text/xml" bind:this={input} onchange={chosen} aria-label="The file from Rekordbox" tabindex="-1" class="sr-only" />

<div class="body">
  {#if why}<p class="error" role="alert">{why}</p>{/if}

  {#if busy === 'read'}
    <p role="status">Reading the file and looking for its songs in your library…</p>
    <Loading height="52px" rows={4} />
  {:else if done}
    <h2 role="status">{what(done) ? 'It is all here' : 'Nothing new'}</h2>
    <p>{what(done) ? `${what(done)}.` : 'Everything you ticked was here already.'}</p>
    {#if done.again?.length}
      <div class="last">
        <p>Song parts, kick and groove of {n(done.again.length, 'song')} were measured with the old beats. Measuring them again takes a few seconds per song.</p>
        <button disabled={measuring} onclick={measure}>{measuring ? 'Measuring…' : 'Measure again'}</button>
      </div>
    {/if}
    <div class="row">
      <button class="primary" onclick={() => onback(true)}>See your playlists</button>
      {#if done.id}<button disabled={!!busy} onclick={undo}><Undo2 size={16} /> Undo the import</button>{/if}
    </div>
  {:else if plan}
    <p class="found" role="status">
      <b>{count(plan.found)}</b> of {n(plan.songs, 'song')} in the file {plan.found === 1 ? 'is' : 'are'} in your library.
    </p>

    <section>
      <div class="head">
        <h2>Playlists</h2>
        {#if ready.length > 1}<button class="link" onclick={() => every(lists, ready)}>{ready.every((i) => lists.has(i)) ? 'None' : 'All'}</button>{/if}
      </div>
      {#if plan.playlists.length}
        <ul class="lists">
          {#each plan.playlists as p, i (i)}
            <li>
              <label class={{ off: !usable(p) }}>
                <input type="checkbox" checked={lists.has(i)} disabled={!usable(p)} onchange={() => flip(lists, i)} />
                <span class="name" title={p.name}>{p.name}</span>
                <span class="muted">
                  {#if p.state === 'same'}already here{:else if !p.songs}empty{:else if p.found === p.songs}{n(p.songs, 'song')}{:else}{count(p.found)} of {n(p.songs, 'song')}{/if}{#if usable(p) && p.state === 'name'}, a second one with this name{/if}
                </span>
              </label>
            </li>
          {/each}
        </ul>
      {:else}<p class="muted">There are none in the file.</p>{/if}
    </section>

    <section>
      <h2>Cue points and loops</h2>
      {#if plan.cues}
        <label><input type="checkbox" bind:checked={cues} /> For {n(plan.cues, 'song')} without cues in Cratewise</label>
      {:else if !plan.other_cues.length}<p class="muted">The file has none that are new here.</p>{/if}
      {#if plan.other_cues.length}
        <div class="head both">
          <p>{n(plan.other_cues.length, 'song has', 'songs have')} other cues in Cratewise. Tick where those from Rekordbox should replace them.</p>
          {#if ids.length > 1}<button class="link" onclick={() => every(theirs, ids)}>{ids.every((i) => theirs.has(i)) ? 'None' : 'All'}</button>{/if}
        </div>
        <ul class="songs">
          {#each all ? plan.other_cues : plan.other_cues.slice(0, FEW) as o (o.song.id)}
            <li>
              <PlayCover trackId={o.song.id} seed={o.song.artist} size={40} name={o.song.title ?? ''} on={player.track?.id === o.song.id && player.playing} onclick={() => hear(o.song)} />
              <label>
                <input type="checkbox" checked={theirs.has(o.song.id)} onchange={() => flip(theirs, o.song.id)} />
                <span class="name" title={o.song.title}>{o.song.title}{#if o.song.artist}<span class="muted"> by {o.song.artist}</span>{/if}</span>
                <span class="muted">{count(o.mine)} here, {count(o.theirs)} from Rekordbox</span>
              </label>
            </li>
          {/each}
        </ul>
        {#if !all && plan.other_cues.length > FEW}<button class="link" onclick={() => (all = true)}>Show all {count(plan.other_cues.length)}</button>{/if}
      {/if}
    </section>

    <section>
      <h2>Beat grids</h2>
      {#if plan.grids}
        <label><input type="checkbox" bind:checked={grids} /> For {n(plan.grids, 'song')}{#if plan.changing}, {count(plan.changing)} with changing tempo{/if}</label>
        <p class="muted">The BPM in Cratewise follows the grid.</p>
      {:else}<p class="muted">The file has none that are new here.</p>{/if}
      {#if plan.kept_grids}<p class="muted">{n(plan.kept_grids, 'grid')} you set by hand {plan.kept_grids === 1 ? 'stays' : 'stay'} as {plan.kept_grids === 1 ? 'it is' : 'they are'}.</p>{/if}
    </section>

    {#each [{ names: plan.missing, of: plan.missing_count, says: 'not in your library' }, { names: plan.unsure, of: plan.unsure_count, says: 'left out, because more than one file fits' }] as g (g.says)}
      {#if g.of}
        <details>
          <summary>{n(g.of, 'song')} {g.says}</summary>
          <ul class="names">{#each g.names as name, i (i)}<li>{name}</li>{/each}</ul>
          {#if g.of > g.names.length}<p class="muted">And {count(g.of - g.names.length)} more.</p>{/if}
        </details>
      {/if}
    {/each}

    <div class="row foot">
      <button class="primary" disabled={!!busy || nothing} onclick={bring}>{busy === 'import' ? 'Importing…' : 'Import'}</button>
      <button disabled={!!busy} onclick={() => input.click()}>Choose another file…</button>
      <span class="muted">You can undo it afterwards.</span>
    </div>
  {:else}
    <ol class="steps">
      <li>In Rekordbox, open <b>File</b> and choose <b>Export Collection in xml format</b>.</li>
      <li>Save the file anywhere, for example on the desktop.</li>
      <li>Choose that file here. You then see what it would bring, and decide.</li>
    </ol>
    <div class="row"><button class="primary" onclick={() => input.click()}><FolderOpen size={16} /> Choose the file…</button></div>
    {#if last?.id}
      <div class="last">
        <p>Imported on {new Date(last.at ?? '').toLocaleDateString()}: {what(last)}.</p>
        <button disabled={!!busy} onclick={undo}><Undo2 size={16} /> Undo</button>
      </div>
    {/if}
  {/if}
</div>

<style>
  .back {
    margin: 0 0 var(--s-5) calc(var(--s-5) * -1);
  }
  .body {
    max-width: 760px;
  }
  h2 {
    margin: 0;
    font-size: var(--t-4);
  }
  p {
    margin: 0;
  }
  .error {
    margin-bottom: var(--s-5);
    color: var(--bad);
  }
  .steps {
    margin: 0 0 var(--s-6);
    padding-left: var(--s-6);
  }
  .steps li {
    padding: var(--s-2) 0;
  }
  .found {
    margin-bottom: var(--s-7);
  }
  section {
    display: grid;
    gap: var(--s-3);
    margin-bottom: var(--s-7);
  }
  .head {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: var(--s-5);
  }
  ul {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .lists,
  .songs,
  .names {
    max-height: 45vh;
    overflow: auto;
  }
  label {
    display: flex;
    flex: 1;
    align-items: center;
    gap: var(--s-4);
    min-width: 0;
    min-height: 36px;
  }
  .off {
    color: var(--muted);
  }
  .name {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .songs li {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    padding: var(--s-2);
  }
  details {
    margin-bottom: var(--s-4);
  }
  summary {
    min-height: 36px;
    cursor: pointer;
  }
  .names li {
    padding: var(--s-1) 0;
    overflow-wrap: anywhere;
  }
  .row {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    margin-top: var(--s-5);
  }
  .foot {
    position: sticky;
    bottom: 0;
    padding: var(--s-4) 0;
    background: var(--bg);
    border-top: 1px solid var(--border);
  }
  .last {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--s-5);
    margin-top: var(--s-8);
    padding-top: var(--s-5);
    border-top: 1px solid var(--border);
  }
</style>
