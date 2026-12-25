<script lang="ts">
  // The track's own genres in the drawer: the most specific ones (with where they come
  // from), suggestions to answer, and adding / removing by hand (the user always wins).
  import { Check, Plus, Undo2, X } from '@lucide/svelte'
  import { api, errorText } from '../lib/api'
  import { genreChange, SOURCE_NAMES, type TrackGenreInfo } from '../lib/genres.svelte'
  import { href } from '../lib/router.svelte'
  import { toast } from '../lib/toast.svelte'
  import GenrePicker from './GenrePicker.svelte'

  let { trackId, copies = [] }: { trackId: number; copies?: number[] } = $props()

  let info = $state<TrackGenreInfo | null>(null)
  let adding = $state(false)

  async function load(id: number) {
    try {
      const d = await api.get<TrackGenreInfo>(`/api/tracks/${id}/genres`)
      if (id === trackId) info = d
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  $effect(() => {
    adding = false
    load(trackId)
  })

  async function verdict(genreId: number, v: 'accepted' | 'rejected' | null, name: string) {
    const ids = [...new Set([trackId, ...copies])]
    const also = ids.length > 1 ? ` (and ${ids.length - 1} other cop${ids.length === 2 ? 'y' : 'ies'})` : ''
    const msg = v === 'accepted' ? `Genre ${name} added${also}.` : v === 'rejected' ? `Not ${name}${also}.` : `${name}: back to automatic${also}.`
    await genreChange(() => api.put('/api/tracks/genres', { track_ids: ids, genre_id: genreId, verdict: v }), msg)
    await load(trackId)
  }

  function from(s: { source: string; raw_name: string | null }): string {
    const name = SOURCE_NAMES[s.source] ?? s.source
    return s.raw_name ? `${name}: “${s.raw_name}”` : name
  }
</script>

{#if info}
  <div class="genres">
    {#each info.genres as g (g.id)}
      <span class="chip" title={`${g.path.join(' › ')} · from ${g.sources.map(from).join(', ')}`}>
        <a href={href('genres', { g: g.id })}>{g.name}</a>
        {#if g.sources.some((s) => s.source === 'user')}<span class="you">You</span>{/if}
        <button class="icon tiny" aria-label={`Not ${g.name}`} title="Not this genre" onclick={() => verdict(g.id, 'rejected', g.name)}><X size={11} /></button>
      </span>
    {:else}
      <span class="faint small">No genre yet</span>
    {/each}
    {#if adding}
      <div class="pick">
        <GenrePicker label="Add a genre" autofocus onpick={(g) => ((adding = false), verdict(g.id, 'accepted', g.name))} exclude={info.genres.map((g) => g.id)} />
      </div>
    {:else}
      <button class="small add" onclick={() => (adding = true)}><Plus size={12} /> Genre</button>
    {/if}
  </div>
  {#each info.suggestions as s (s.id + s.source)}
    <div class="sugg small">
      <span class="dotted">{s.name}?</span>
      <span class="faint">{s.source === 'tempo' ? 'the tempo fits' : (SOURCE_NAMES[s.source] ?? s.source)}</span>
      <button class="small" onclick={() => verdict(s.id, 'accepted', s.name)}><Check size={12} /> Yes</button>
      <button class="small" onclick={() => verdict(s.id, 'rejected', s.name)}><X size={12} /> No</button>
    </div>
  {/each}
  {#if info.rejected.length}
    <div class="faint small rej">
      Not:
      {#each info.rejected as r (r.id)}
        <span>{r.name} <button class="icon tiny" aria-label={`Take back “not ${r.name}”`} title="Take back" onclick={() => verdict(r.id, null, r.name)}><Undo2 size={11} /></button></span>
      {/each}
    </div>
  {/if}
  {#if info.tag}<div class="faint small">Tag: {info.tag}</div>{/if}
{/if}

<style>
  .genres {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
    align-items: center;
  }
  .chip {
    display: inline-flex;
    align-items: center;
    gap: 0.2rem;
    padding: 0.1rem 0.2rem 0.1rem 0.55rem;
    border-radius: 999px;
    background: var(--surface-3);
    font-size: 0.82rem;
  }
  .chip a {
    color: var(--text);
    text-decoration: none;
  }
  .chip a:hover {
    text-decoration: underline;
  }
  .you {
    font-size: 0.65rem;
    color: var(--accent);
  }
  .tiny {
    width: 1.3rem;
    height: 1.3rem;
  }
  .add {
    padding: 0.1rem 0.5rem;
  }
  .pick {
    width: 15rem;
  }
  .sugg {
    display: flex;
    flex-wrap: wrap;
    white-space: nowrap;
    gap: 0.4rem;
    align-items: center;
    margin-top: 0.4rem;
  }
  .dotted {
    border: 1px dashed var(--border-strong, var(--faint));
    border-radius: 999px;
    padding: 0.05rem 0.5rem;
  }
  .rej {
    margin-top: 0.35rem;
    display: flex;
    gap: 0.4rem;
    align-items: center;
    flex-wrap: wrap;
  }
  .small {
    font-size: 0.8rem;
  }
</style>
