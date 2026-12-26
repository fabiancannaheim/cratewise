<script lang="ts">
  // The genre part of the library filters (PLAN_GENRES.md 6). A genre includes the ones
  // below it (House finds Deep House); "only" leaves those out. Several genres: any of them.
  import { X } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { genreState, loadGenres } from '../lib/genres.svelte'
  import GenrePicker from './GenrePicker.svelte'

  let {
    params,
    update,
  }: {
    params: URLSearchParams
    update: (changes: Record<string, string | null>) => void
  } = $props()

  onMount(() => {
    loadGenres()
  })

  const ids = (name: string) =>
    (params.get(name) ?? '')
      .split(',')
      .filter((v) => /^\d+$/.test(v))
      .map(Number)
  const incl = $derived(ids('genre'))
  const only = $derived(ids('genre_only'))
  const excl = $derived(ids('genre_not'))
  const none = $derived(params.get('genre_none') === 'true')
  const oldTag = $derived(params.has('genre') && !incl.length ? params.get('genre') : null)
  const count = $derived(incl.length + only.length + excl.length + (none ? 1 : 0) + (oldTag ? 1 : 0) + (params.get('genre_tag') ? 1 : 0))

  const name = (id: number) => genreState.byId.get(id)?.name ?? `#${id}`
  const set = (key: string, list: number[]) => ({ [key]: list.length ? list.join(',') : null })

  function include(id: number) {
    update({ ...set('genre', [...incl.filter((x) => x !== id), id]), ...set('genre_not', excl.filter((x) => x !== id)), genre_none: null })
  }
  function exclude(id: number) {
    update({ ...set('genre_not', [...excl.filter((x) => x !== id), id]), ...set('genre', incl.filter((x) => x !== id)), ...set('genre_only', only.filter((x) => x !== id)) })
  }
  function toggleOnly(id: number) {
    if (only.includes(id)) update({ ...set('genre_only', only.filter((x) => x !== id)), ...set('genre', [...incl, id]) })
    else update({ ...set('genre_only', [...only, id]), ...set('genre', incl.filter((x) => x !== id)) })
  }
  function clearAll() {
    update({ genre: null, genre_only: null, genre_not: null, genre_none: null, genre_tag: null })
  }
</script>

<div class="genre-pop">
      <GenrePicker label="Show tracks of genre" placeholder="Show a genre…" onpick={(g) => include(g.id)} exclude={[...incl, ...only]} />
      {#if incl.length || only.length}
        <div class="group">
          <span class="muted small">Showing (any of)</span>
          {#each [...incl, ...only] as id (id)}
            <div class="chiprow">
              <span class="chip">{name(id)}</span>
              <label class="small"><input type="checkbox" checked={only.includes(id)} onchange={() => toggleOnly(id)} /> only this, not the ones below</label>
              <button class="icon tiny" aria-label={`Leave out ${name(id)} instead`} title="Leave it out instead" onclick={() => exclude(id)}>−</button>
              <button class="icon tiny" aria-label={`Remove ${name(id)}`} onclick={() => update({ ...set('genre', incl.filter((x) => x !== id)), ...set('genre_only', only.filter((x) => x !== id)) })}><X size={11} /></button>
            </div>
          {/each}
        </div>
      {/if}
      <GenrePicker label="Leave out genre" placeholder="Leave out a genre…" onpick={(g) => exclude(g.id)} exclude={excl} />
      {#if excl.length}
        <div class="group">
          <span class="muted small">Leaving out</span>
          {#each excl as id (id)}
            <span class="chip out">{name(id)} <button class="icon tiny" aria-label={`Stop leaving out ${name(id)}`} onclick={() => update(set('genre_not', excl.filter((x) => x !== id)))}><X size={11} /></button></span>
          {/each}
        </div>
      {/if}
      <label class="small"
        ><input type="checkbox" checked={none} onchange={(e) => update({ genre_none: (e.target as HTMLInputElement).checked ? 'true' : null, genre: null, genre_only: null })} /> Only tracks with no genre yet</label
      >
      <div class="row">
        <span class="small muted">Genre tag contains</span>
        <input
          value={params.get('genre_tag') ?? oldTag ?? ''}
          aria-label="Genre tag contains"
          onchange={(e) => update({ genre_tag: (e.target as HTMLInputElement).value || null, ...(oldTag ? { genre: null } : {}) })}
        />
      </div>
      {#if count}<button class="small link" onclick={clearAll}>Clear genre filters</button>{/if}
</div>

<style>
  .genre-pop {
    width: 21rem;
    display: flex;
    flex-direction: column;
    gap: var(--s-4);
  }
  .group {
    display: flex;
    flex-direction: column;
    gap: var(--s-2);
  }
  .chiprow {
    display: flex;
    gap: var(--s-3);
    align-items: center;
  }
  .chip {
    display: inline-flex;
    align-items: center;
    gap: var(--s-1);
    padding: 0 var(--s-3);
    border-radius: var(--r-full);
    background: var(--accent-soft);
    font-size: var(--t-2);
    width: fit-content;
  }
  .chip.out {
    background: var(--surface-3);
    text-decoration: line-through;
  }
  .tiny {
    width: 1.3rem;
    height: 1.3rem;
  }
  .row {
    display: flex;
    gap: var(--s-3);
    align-items: center;
  }
  .row input {
    flex: 1;
  }
</style>
