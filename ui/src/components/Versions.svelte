<script lang="ts">
  // Two versions of an own track (S4): choose on the left, hear and read what changed on the right.
  import { onDestroy, onMount } from 'svelte'
  import { FolderOpen, History, Pause, Play, X } from '@lucide/svelte'
  import * as f from '../lib/format'
  import { sentences } from '../lib/reference.svelte'
  import { ear, elapsed, PIECE_S, stop } from '../lib/together.svelte'
  import { addNote, choose, dropNote, hear, hearAt, list, noteAt, open, pair, said, setFolder, song, tick, v, type Version } from '../lib/versions.svelte'
  import Dialog from './Dialog.svelte'
  import EmptyState from './EmptyState.svelte'
  import FolderPicker from './FolderPicker.svelte'
  import Loading from './Loading.svelte'
  import Select from './Select.svelte'
  import SongPicker from './SongPicker.svelte'
  import StudioHead from './StudioHead.svelte'
  import VersionWave from './VersionWave.svelte'

  const MANY = 12
  let choosing = $state(false)
  let folder = $state('')
  let other = $state(false)
  let all = $state(false)
  let text = $state('')
  onMount(open)
  onDestroy(stop)

  const s = $derived(song())
  const r = $derived(v.result)
  const where = $derived(r ? said(r, v.bpm) : [])
  const sound = $derived(r?.sound && r.same ? sentences(r.sound, 'before') : [])
  const notes = $derived(r ? v.notes.map((note) => ({ note, at: noteAt(r, note) })) : [])
  const others = $derived(s?.versions.filter((x) => x.path !== v.a?.path) ?? [])
  const day = (x: Version) => new Date(x.at).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })

  const option = (x: Version) => ({ value: x.path, label: x.name, hint: x.at && day(x) })
  const olderOnes = $derived([
    ...others.map(option),
    ...(v.b && !others.some((x) => x.path === v.b?.path) ? [option(v.b)] : []),
    { value: '…', label: 'Another file…' },
  ])

  function older(path: string) {
    if (path === '…') other = true
    else void pair(v.a, others.find((x) => x.path === path) ?? null)
  }
  function newer(path: string) {
    const i = s!.versions.findIndex((x) => x.path === path)
    void pair(s!.versions[i], s!.versions[i + 1] ?? s!.versions.find((x) => x.path !== path) ?? null)
  }
  /** Where the note goes: the moment that is heard, or the chosen one. */
  const here = () => v.at + (ear.playing ? (elapsed() ?? 0) : 0)
  async function note(e: SubmitEvent) {
    e.preventDefault()
    if (!text.trim() || !s || !v.a) return
    if (await addNote({ song: s.key, version: v.a.name, at_ms: Math.round(here() * 1000), text: text.trim(), done: false })) text = ''
  }
  /** 1 and 2 switch while listening, the space bar plays. */
  function keydown(e: KeyboardEvent) {
    if (!r || other || choosing || e.ctrlKey || e.metaKey || e.altKey || (e.target as HTMLElement).closest('input, select, textarea')) return
    if (e.key === '1' || (e.key === '2' && r.old)) hear(Number(e.key) - 1)
    else if (e.key === ' ' && !(e.target as HTMLElement).closest('button, [role="slider"]')) ear.playing ? stop() : void hearAt(v.at)
    else return
    e.preventDefault()
  }
</script>

<svelte:window onkeydown={keydown} />

<div class="studio">
  <div class="choose">
    <StudioHead />
    <p class="muted">Hear and see what changed between two bounces of the same track.</p>
    {#if v.folder}
      <div class="folder"><span class="clip muted" title={v.folder}>{v.folder}</span><button class="small" onclick={() => ((folder = v.folder), (choosing = true))}>Change…</button></div>
      {#if v.listError}<Loading error={v.listError} onretry={() => void list(v.folder)} />
      {:else if !v.songs}<Loading rows={6} />
      {:else if !v.songs.length}<p>No audio files in this folder.</p>
      {:else}
        <ul aria-label="My tracks">
          {#each v.songs as x (x.key)}
            <li>
              <button class={['ghost', { on: x.key === v.key }]} aria-pressed={x.key === v.key} onclick={() => choose(x)}>
                <b>{x.title}</b>
                <span class="muted">{f.plural(x.versions.length, 'version')}{x.notes ? `, ${f.plural(x.notes, 'open note')}` : ''}</span>
              </button>
            </li>
          {/each}
        </ul>
        {#if v.more}<p class="muted small">Only the first 5,000 files are shown. Choose a smaller folder.</p>{/if}
      {/if}
    {:else}<button class="primary" onclick={() => (choosing = true)}><FolderOpen size={16} /> Choose the folder of my bounces…</button>{/if}
    <p class="muted small">Your files are only read. Files belong together by their names: “Night Bus v3” and “Night Bus final” are one track.</p>
  </div>

  <div class="result" aria-busy={v.busy}>
    {#if !v.a}
      <EmptyState icon={History} title={v.songs?.length ? 'Choose a track' : 'What did I change since last week?'} text={v.songs?.length ? 'Its two newest versions are compared.' : 'For music you make yourself: choose the folder you export your tracks to. Cratewise finds “Night Bus v1” and “Night Bus v2”, plays them in step and says what changed.'} />
    {:else}
      <header>
        <h2>{s?.title}</h2>
        <div class="pair"><span>Newer</span><Select label="Newer version" wide value={v.a.path} options={(s?.versions ?? []).map(option)} onchange={newer} /></div>
        <div class="pair"><span>Older</span><Select label="Older version" wide value={v.b?.path ?? ''} placeholder="None yet" options={olderOnes} onchange={older} /></div>
      </header>
      {#if v.error}<Loading error={v.error} onretry={() => void pair(v.a, v.b)} />
      {:else if !r}
        <div class="wait" role="status">
          <h2>Listening to version {Math.min(v.done + 1, v.b ? 2 : 1)} of {v.b ? 2 : 1}</h2>
          <progress max={v.b ? 2 : 1} value={v.done} aria-label="Versions measured"></progress>
          <p class="muted">A few seconds each, only the first time.</p>
        </div>
      {:else}
        <section class="listen" aria-label="Listen">
          <button class="icon primary go" title={ear.playing ? 'Stop' : 'Play'} aria-label={ear.playing ? 'Stop' : 'Play'} disabled={ear.loading} onclick={() => (ear.playing ? stop() : hearAt(v.at))}>
            {#if ear.playing}<Pause size={20} />{:else}<Play size={20} />{/if}
          </button>
          {#if r.old}
            <div class="who" role="group" aria-label="Which version you hear">
              {#each ['Newer', 'Older'] as name, i (name)}<button aria-pressed={ear.heard === i} onclick={() => hear(i)}><kbd>{i + 1}</kbd>{name}</button>{/each}
            </div>
          {/if}
          <p class="muted small">{r.old ? `${PIECE_S} seconds of both in step, equally loud. Switch while it plays; click the picture to go elsewhere.` : `Click the picture to hear ${PIECE_S} seconds from there.`}</p>
          {#if ear.error}<p class="tone-bad" role="alert">{ear.error}</p>{/if}
        </section>

        {#if !r.same}<p class="tone-warn" role="status">These two don't seem to be versions of the same track, so they aren't lined up.</p>{/if}
        <VersionWave {r} at={v.at} playing={ear.playing} {notes} onplay={(x) => void hearAt(x)} onseek={(x) => (stop(), (v.at = x))} />

        <div class="columns">
          {#if r.old && r.same}
            <section aria-label="What changed">
              <h2>What changed</h2>
              {#if where.length}
                <ul class="where">
                  {#each all ? where : where.slice(0, MANY) as w, i (i)}<li><button class="ghost" onclick={() => void hearAt(w.at - 2)}><Play size={15} /><span class="num muted">{w.when}</span><span>{w.text}</span></button></li>{/each}
                </ul>
                {#if where.length > MANY && !all}<button class="small" onclick={() => (all = true)}>Show {where.length - MANY} more</button>{/if}
              {/if}
              {#if sound.length}<h3>Over the whole track</h3><ul class="said">{#each sound as x (x)}<li>{x}</li>{/each}</ul>{/if}
              {#if !where.length && !sound.length}<p>Nothing that Cratewise can measure. Your ears may still find something.</p>{/if}
            </section>
          {/if}
          <section aria-label="Notes">
            <h2>Notes</h2>
            <form onsubmit={note}>
              <input bind:value={text} maxlength="2000" aria-label="Note at this moment" placeholder="Note at {f.duration(v.at)}, e.g. kick too loud" />
              <button type="submit" disabled={!text.trim()}>Add</button>
            </form>
            <ul class="notes">
              {#each notes as { note: n, at } (n.id)}
                <li class={{ done: n.done }}>
                  <input type="checkbox" checked={n.done} aria-label="Done: {n.text}" onchange={() => void tick(n)} />
                  <button class="ghost small num" aria-label="Play from {f.duration(at)}" onclick={() => void hearAt(at)}>{f.duration(at)}</button>
                  <span class="text">{n.text}{#if n.version !== v.a.name}<span class="muted small">from {n.version}</span>{/if}</span>
                  <button class="icon ghost" title="Remove" aria-label="Remove note: {n.text}" onclick={() => void dropNote(n)}><X size={16} /></button>
                </li>
              {/each}
            </ul>
            {#if !notes.length}<p class="muted">Write down what to fix. A note stays with the track, also for the next bounce.</p>{/if}
          </section>
        </div>
        {#if r.new.capped || r.old?.capped}<p class="muted small">Only the first 10 minutes are compared.</p>{/if}
      {/if}
    {/if}
  </div>
</div>

{#if choosing}
  <Dialog title="Where are your bounces?" width="36rem" onclose={() => (choosing = false)}>
    <FolderPicker bind:value={folder} />
    <p class="muted">Subfolders are included, Ableton's own sample folders are left out.</p>
    {#snippet buttons()}
      <button onclick={() => (choosing = false)}>Cancel</button>
      <button class="primary" disabled={!folder.trim()} onclick={() => ((choosing = false), setFolder(folder.trim()))}>Show my tracks</button>
    {/snippet}
  </Dialog>
{/if}
{#if other}<SongPicker title="Compare with" start="file" only="file" onpick={(x) => { other = false; if ('path' in x.source) void pair(v.a, { path: x.source.path, name: x.title, folder: '', at: '' }) }} onclose={() => (other = false)} />{/if}

<style>
  .studio {
    height: 100%;
    display: grid;
    grid-template-columns: minmax(17rem, 21rem) minmax(0, 1fr);
  }
  .choose {
    display: flex;
    flex-direction: column;
    gap: var(--s-6);
    padding: var(--s-7);
    background: var(--surface);
    overflow: auto;
  }
  .choose > :global(*) {
    flex-shrink: 0;
  }
  p,
  h2 {
    margin: 0;
  }
  h2 {
    font-size: var(--t-4);
    overflow-wrap: anywhere;
  }
  h3 {
    margin: var(--s-6) 0 0;
    font-size: var(--t-3);
  }
  .folder {
    display: flex;
    align-items: center;
    gap: var(--s-4);
  }
  .folder .clip {
    flex: 1;
    direction: rtl;
    text-align: left;
  }
  ul {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .choose li button {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    width: 100%;
    height: auto;
    padding: var(--s-4) var(--s-5);
    color: var(--text);
    text-align: left;
    overflow-wrap: anywhere;
  }
  .choose li .on {
    background: var(--surface-3);
  }
  .choose li b,
  .choose li span {
    min-width: 0;
    white-space: normal;
  }
  .result {
    display: flex;
    flex-direction: column;
    gap: var(--s-7);
    padding: var(--s-7);
    overflow: auto;
  }
  .result > :global(*) {
    flex-shrink: 0;
  }
  header {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-4) var(--s-6);
  }
  header h2 {
    flex: 1 1 100%;
    font-size: var(--t-5);
  }
  .pair {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    min-width: 0;
    color: var(--muted);
  }
  .wait {
    display: grid;
    gap: var(--s-5);
    max-width: 26rem;
    margin: var(--s-9) auto;
    width: 100%;
  }
  progress {
    width: 100%;
  }
  .listen {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-4) var(--s-5);
  }
  .listen .go {
    background: var(--accent);
    color: var(--accent-text);
    width: var(--control-l);
    height: var(--control-l);
    border-radius: var(--r-full);
  }
  .who {
    display: flex;
    gap: var(--s-3);
  }
  .who button[aria-pressed='true'] {
    background: var(--accent-soft);
    border-color: var(--accent);
  }
  .columns {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(24rem, 1fr));
    gap: var(--s-7);
    align-items: start;
  }
  .columns section {
    display: grid;
    justify-items: start;
    gap: var(--s-4);
  }
  .columns ul,
  form {
    width: 100%;
  }
  .where button {
    display: grid;
    grid-template-columns: auto 7.5rem minmax(0, 1fr);
    justify-content: start;
    align-items: center;
    gap: var(--s-4);
    width: 100%;
    height: auto;
    min-height: var(--control);
    color: var(--text);
    text-align: left;
    white-space: normal;
  }
  .columns .said {
    display: grid;
    gap: var(--s-3);
    padding-left: var(--s-6);
    list-style: disc;
  }
  form {
    display: flex;
    gap: var(--s-4);
  }
  form input {
    flex: 1;
    min-width: 0;
  }
  .notes li {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    min-height: var(--control);
  }
  .notes .text {
    flex: 1;
    min-width: 0;
    overflow-wrap: anywhere;
  }
  .notes .text span {
    display: block;
  }
  .done .text {
    color: var(--muted);
    text-decoration: line-through;
  }
</style>
