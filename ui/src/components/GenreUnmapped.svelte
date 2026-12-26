<script lang="ts">
  // Names from tags that don't map to an own genre yet (PLAN_GENRES.md 5.4), most tracks
  // first: a few decisions cover most of the library. Picking a target shows how many
  // tracks would change before anything is saved.
  import { Check, EyeOff, Sparkles, X } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { api, errorText } from '../lib/api'
  import { genreChange, genreState, type GenreNode, type Unmapped } from '../lib/genres.svelte'
  import { href } from '../lib/router.svelte'
  import EmptyState from './EmptyState.svelte'
  import GenrePicker from './GenrePicker.svelte'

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
      if (draft[r.norm]) draft[r.norm].preview = changed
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
      kind === 'ignore' ? `“${r.raw}” will be ignored.` : `“${r.raw}” → ${names}.`,
    )
    if (res) {
      delete draft[r.norm]
      await load()
      onchanged?.()
    }
  }

  async function createHere(r: Unmapped, name: string) {
    const made = await genreChange(() => api.post<{ id: number }>('/api/genres', { name }))
    if (made) stage(r, [...(draft[r.norm]?.ids ?? []), made.id])
  }
</script>

{#if error}
  <p class="error">{error}</p>
{:else if loaded && !rows.length}
  <EmptyState icon={Sparkles} title="Every genre tag is mapped" text="New names from future scans show up here." />
{:else}
  <p class="muted small">
    {rows.length} name{rows.length === 1 ? '' : 's'} in your file tags that Cratewise doesn't know yet. Pick the genre (or several), or ignore junk.
    Type a new name to create a genre right here.
  </p>
  {#if rows.length > 10}<input class="find" type="search" placeholder="Find a name…" aria-label="Find a name" bind:value={find} oninput={() => (shown = STEP)} />{/if}
  <ul class="rows">
    {#each listed.slice(0, shown) as r (r.norm)}
      <li class="card">
        <div class="head">
          <strong class="raw">{r.raw}</strong>
          <span class="muted small">{r.tracks.toLocaleString()} track{r.tracks === 1 ? '' : 's'} · from file tags</span>
          <span class="spacer"></span>
          <button class="small" onclick={() => save(r, [], 'ignore')} title="Not a genre (junk, shop name …)"><EyeOff size={13} /> Ignore</button>
        </div>
        <div class="examples small faint">
          {#each r.examples as ex (ex.id)}<a href={href('library', { track: ex.id })}>{ex.artist ?? '?'} – {ex.title ?? '?'}</a>{/each}
        </div>
        {#if r.suggestions.length}
          <div class="line">
            <span class="small muted">Suggested:</span>
            {#each r.suggestions as s (s.ids.join())}
              <button class="small sugg" onclick={() => stage(r, s.ids)}>{s.names.join(' + ')}{s.kind === 'split' ? ' (split)' : ''}</button>
            {/each}
          </div>
        {/if}
        <div class="line">
          <div class="pick">
            <GenrePicker label={`Map “${r.raw}” to`} placeholder="Map to a genre…" onpick={(g) => add(r, g)} oncreate={(name) => createHere(r, name)} exclude={draft[r.norm]?.ids ?? []} />
          </div>
          {#if draft[r.norm]?.ids.length}
            {#each draft[r.norm].ids as id (id)}
              <span class="chip">{genreState.byId.get(id)?.name}
                <button class="icon tiny" aria-label="Remove" onclick={() => stage(r, draft[r.norm].ids.filter((x) => x !== id))}><X size={11} /></button></span>
            {/each}
            <span class="small muted">{draft[r.norm].preview === null ? '…' : `${draft[r.norm].preview} track${draft[r.norm].preview === 1 ? '' : 's'} change`}</span>
            <button class="small primary" onclick={() => save(r, draft[r.norm].ids)}><Check size={13} /> Save</button>
          {/if}
        </div>
      </li>
    {/each}
  </ul>
  {#if listed.length > shown}<button class="more" onclick={() => (shown += STEP)}>Show more ({listed.length - shown} left)</button>{/if}
{/if}

<style>
  .find {
    width: 260px;
    margin-bottom: var(--s-4);
  }
  .more {
    margin-top: var(--s-4);
  }
  .rows {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: var(--s-4);
  }
  li {
    padding: var(--s-5) var(--s-5);
    display: flex;
    flex-direction: column;
    gap: var(--s-3);
  }
  .head,
  .line {
    display: flex;
    gap: var(--s-3);
    align-items: center;
    flex-wrap: wrap;
  }
  .raw {
    font-size: var(--t-3);
  }
  .spacer {
    flex: 1;
  }
  .examples {
    display: flex;
    gap: var(--s-5);
    flex-wrap: wrap;
  }
  .examples a {
    color: var(--muted);
  }
  .pick {
    width: 18rem;
  }
  .chip {
    display: inline-flex;
    align-items: center;
    gap: var(--s-1);
    padding: 0 var(--s-3);
    border-radius: var(--r-full);
    background: color-mix(in srgb, var(--accent) 16%, transparent);
    font-size: var(--t-2);
  }
  .tiny {
    width: 1.3rem;
    height: 1.3rem;
  }
</style>
