<script lang="ts">
  // Names from tags that don't mean an own genre yet (PLAN_GENRES.md 5.4), most songs first:
  // a few answers cover most of the library. The best guess is one click; picking something
  // else shows how many songs would change. Every answer can be undone.
  import { Check, Sparkles, X } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { api, errorText } from '../lib/api'
  import { genreChange, genreState, type GenreNode, type Unmapped } from '../lib/genres.svelte'
  import { href } from '../lib/router.svelte'
  import { play, player, type Playing } from '../lib/player.svelte'
  import { toast } from '../lib/toast.svelte'
  import EmptyState from './EmptyState.svelte'
  import GenrePicker from './GenrePicker.svelte'
  import Loading from './Loading.svelte'
  import PlayCover from './PlayCover.svelte'

  let { onchanged }: { onchanged?: () => void } = $props()

  let rows = $state<Unmapped[]>([])
  let loaded = $state(false)
  const STEP = 30
  let shown = $state(STEP)
  let find = $state('')
  const listed = $derived(rows.filter((r) => r.raw.toLowerCase().includes(find.trim().toLowerCase())))
  let error = $state<string | null>(null)
  let draft = $state<Record<string, { ids: number[]; preview: number | null }>>({})

  async function load() {
    try {
      rows = await api.get<Unmapped[]>('/api/genres/unmapped')
      error = null
    } catch (e) {
      error = errorText(e)
    } finally {
      loaded = true
    }
  }
  onMount(load)

  async function stage(r: Unmapped, ids: number[]) {
    draft[r.norm] = { ids, preview: null }
    try {
      const { changed } = await api.post<{ changed: number }>('/api/genre-map/preview', { raw: r.raw, targets: ids })
      const now = draft[r.norm]
      if (now && now.ids.join() === ids.join()) now.preview = changed
    } catch {
      /* the preview is only a hint */
    }
  }

  function add(r: Unmapped, g: GenreNode) {
    const now = draft[r.norm]?.ids ?? []
    if (!now.includes(g.id)) stage(r, [...now, g.id])
  }

  async function save(r: Unmapped, ids: number[], kind: 'genre' | 'ignore' = 'genre') {
    const names = ids.map((i) => genreState.byId.get(i)?.name).join(' + ')
    const res = await genreChange(
      () => api.post<{ changed: number }>('/api/genre-map', { raw: r.raw, targets: ids, kind }),
    )
    if (res) {
      toast(kind === 'ignore' ? `“${r.raw}” is not a genre.` : `“${r.raw}” is ${names} now: ${songs(res.changed)} changed.`, {
        action: { label: 'Undo', run: () => undo(r) },
      })
      delete draft[r.norm]
      await load()
      onchanged?.()
    }
  }

  async function undo(r: Unmapped) {
    const q = new URLSearchParams({ raw: r.raw })
    if (await genreChange(() => api.del(`/api/genre-map?${q}`), `“${r.raw}” is open again.`)) {
      await load()
      onchanged?.()
    }
  }

  const songs = (n: number) => `${n.toLocaleString()} song${n === 1 ? '' : 's'}`

  async function createHere(r: Unmapped, name: string) {
    const made = await genreChange(() => api.post<{ id: number }>('/api/genres', { name }))
    if (made) stage(r, [...(draft[r.norm]?.ids ?? []), made.id])
  }
</script>

{#if error || !loaded}
  <Loading {error} onretry={load} />
{:else if !rows.length}
  <EmptyState icon={Sparkles} title="Every genre name is understood" text="New names from future scans show up here." />
{:else}
  <div class="top">
    <p class="muted">What do these names in your files mean? One answer covers every song that has it.</p>
    {#if rows.length > 10}<input type="search" placeholder="Find a name…" aria-label="Find a name" bind:value={find} oninput={() => (shown = STEP)} />{/if}
  </div>
  <ul class="rows">
    {#each listed.slice(0, shown) as r (r.norm)}
      {@const d = draft[r.norm]}
      <li>
        <div class="who">
          <h2>{r.raw}</h2>
          <span class="muted">{songs(r.tracks)}</span>
        </div>
        <ul class="examples" aria-label="Songs with this name">
          {#each r.examples as ex (ex.id)}
            <li>
              <PlayCover trackId={ex.has_artwork ? ex.id : null} seed={ex.artist} size={40} name={ex.title ?? 'this song'} on={player.track?.id === ex.id && player.playing} onclick={() => play(ex as Playing)} />
              <a href={href('library', { track: ex.id })}><strong>{ex.title ?? 'No title'}</strong><span class="muted">{ex.artist ?? 'Unknown artist'}</span></a>
            </li>
          {/each}
        </ul>
        <div class="answer">
          {#if d?.ids.length}
            <div class="line">
              {#each d.ids as id (id)}
                <span class="chip">{genreState.byId.get(id)?.name}
                  <button class="icon" aria-label="Not {genreState.byId.get(id)?.name}" onclick={() => stage(r, d.ids.filter((x) => x !== id))}><X size={14} /></button></span>
              {/each}
            </div>
            <div class="line">
              <button class="primary" onclick={() => save(r, d.ids)}><Check size={15} /> Save</button>
              <span class="muted">{d.preview === null ? '…' : `${songs(d.preview)} will change`}</span>
            </div>
          {:else if r.suggestions.length}
            <div class="line">
              {#each r.suggestions as s, i (s.ids.join())}
                <button class={{ primary: i === 0 }} title={s.kind === 'split' ? 'Both genres' : 'A similar name'} onclick={() => save(r, s.ids)}>{#if i === 0}<Check size={15} /> {/if}{s.names.join(' + ')}</button>
              {/each}
            </div>
          {/if}
          <div class="line">
            <div class="pick">
              <GenrePicker label={`“${r.raw}” means`} placeholder={d?.ids.length ? 'And another genre…' : r.suggestions.length ? 'Something else…' : 'Which genre is it?'} onpick={(g) => add(r, g)} oncreate={(name) => createHere(r, name)} exclude={d?.ids ?? []} />
            </div>
            <button class="ghost" title="A shop name, junk: leave it out" onclick={() => save(r, [], 'ignore')}>Not a genre</button>
          </div>
        </div>
      </li>
    {:else}<li class="muted">No name like that.</li>{/each}
  </ul>
  {#if listed.length > shown}<button class="more" onclick={() => (shown += STEP)}>Show more ({listed.length - shown} left)</button>{/if}
{/if}

<style>
  .top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--s-6);
  }
  .top p {
    margin: 0;
  }
  .top input {
    width: 260px;
  }
  .more {
    margin-top: var(--s-6);
  }
  ul {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  .rows > li {
    display: grid;
    grid-template-columns: minmax(0, 14rem) minmax(0, 1fr) minmax(0, 24rem);
    gap: var(--s-7);
    padding: var(--s-6) 0;
    border-bottom: 1px solid var(--border);
  }
  @media (max-width: 1000px) {
    .rows > li {
      grid-template-columns: minmax(0, 1fr);
      gap: var(--s-5);
    }
  }
  h2 {
    margin: 0;
    font-size: var(--t-4);
    overflow-wrap: anywhere;
  }
  .examples {
    display: grid;
    gap: var(--s-3);
    align-content: start;
  }
  .examples li {
    display: flex;
    align-items: center;
    gap: var(--s-5);
    min-width: 0;
  }
  .examples a {
    display: grid;
    min-width: 0;
    color: var(--text);
    text-decoration: none;
  }
  .examples a:hover strong {
    text-decoration: underline;
  }
  .examples strong,
  .examples span {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .examples span {
    font-size: var(--t-2);
  }
  .answer {
    display: grid;
    gap: var(--s-4);
    align-content: start;
  }
  .line {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-4);
  }
  .pick {
    flex: 1;
    min-width: 12rem;
  }
  .chip {
    display: inline-flex;
    align-items: center;
    padding-left: var(--s-5);
    border-radius: var(--r-full);
    background: var(--accent-row);
  }
</style>
