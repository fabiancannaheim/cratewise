<script lang="ts">
  // Genre suggestions waiting for an answer (M15, M24): from similar tracks in the library,
  // the sound models, or the tempo ("Slow House?" for a House track at 105 BPM). Grouped by genre so one click can answer many.
  import { Check, X } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { api } from '../lib/api'
  import { refreshCounts } from '../lib/counts.svelte'
  import { genreChange, whyGenre } from '../lib/genres.svelte'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { href } from '../lib/router.svelte'

  type Item = {
    track_id: number
    genre_id: number
    name: string
    source: string
    raw_name: string | null
    artist: string | null
    title: string | null
    mix: string | null
    bpm: number | null
    genre_names: string | null
    filename: string
  }

  let { count = $bindable(0) }: { count?: number } = $props()

  let items = $state<Item[]>([])
  let total = $state(0)

  async function load() {
    try {
      const r = await api.get<{ items: Item[]; total: number }>('/api/genres/suggestions', { limit: 200 })
      items = r.items
      total = r.total
      count = r.total
    } catch {
      /* the main list still works */
    }
  }

  onMount(() => {
    load()
    return whenJobFinishes(load)
  })

  const groups = $derived.by(() => {
    const m = new Map<number, { id: number; name: string; items: Item[] }>()
    for (const it of items) {
      if (!m.has(it.genre_id)) m.set(it.genre_id, { id: it.genre_id, name: it.name, items: [] })
      m.get(it.genre_id)!.items.push(it)
    }
    return [...m.values()]
  })

  async function decide(genreId: number, name: string, ids: number[], yes: boolean) {
    const n = ids.length
    await genreChange(
      () => api.put('/api/tracks/genres', { track_ids: ids, genre_id: genreId, verdict: yes ? 'accepted' : 'rejected' }),
      yes ? `${name} added to ${n} track${n === 1 ? '' : 's'}.` : `Not ${name}: ${n} track${n === 1 ? '' : 's'}.`,
    )
    await load()
    refreshCounts()
  }
</script>

{#if groups.length}
  <section class="genres">
    <h2>Genre suggestions <span class="muted small">{total.toLocaleString()} track{total === 1 ? '' : 's'}</span></h2>
    <p class="muted small">Similar tracks you own, the sound or the tempo point to these. The surest are on top. Say yes where it's right; “no” isn't asked again.</p>
    {#each groups as g (g.id)}
      <div class="card group">
        <div class="ghead">
          <strong>Are these <a href={href('genres', { g: g.id })}>{g.name}</a>?</strong>
          <span class="muted small">{g.items.length} track{g.items.length === 1 ? '' : 's'}</span>
          <span class="spacer"></span>
          {#if g.items.length > 1}
            <button class="small" onclick={() => decide(g.id, g.name, g.items.map((i) => i.track_id), true)}><Check size={13} /> Yes to all</button>
            <button class="small" onclick={() => decide(g.id, g.name, g.items.map((i) => i.track_id), false)}><X size={13} /> No to all</button>
          {/if}
        </div>
        <table class="plain">
          <thead><tr><th>Track</th><th>Genre now</th><th>Why</th><th class="num">BPM</th><th><span class="sr-only">Decide</span></th></tr></thead>
          <tbody>
            {#each g.items as it (it.track_id)}
              <tr>
                <td><a href={href('library', { track: it.track_id })}>{it.artist ?? '?'} – {it.title ?? it.filename}{#if it.mix}{' '}<span class="muted">{it.mix}</span>{/if}</a></td>
                <td class="muted small">{it.genre_names ?? 'none'}</td>
                <td class="muted small">{whyGenre(it)}</td>
                <td class="num">{it.bpm ? Math.round(it.bpm) : ''}</td>
                <td class="act">
                  <button class="small" aria-label={`Yes, ${it.title ?? it.filename} is ${g.name}`} onclick={() => decide(g.id, g.name, [it.track_id], true)}><Check size={13} /> Yes</button>
                  <button class="small" aria-label={`No, ${it.title ?? it.filename} is not ${g.name}`} title="No" onclick={() => decide(g.id, g.name, [it.track_id], false)}><X size={13} /> No</button>
                </td>
              </tr>
            {/each}
          </tbody>
        </table>
      </div>
    {/each}
  </section>
{/if}

<style>
  .genres {
    margin-bottom: var(--s-6);
  }
  h2 {
    font-size: var(--t-3);
    margin: 0 0 var(--s-1);
  }
  p {
    margin: 0 0 var(--s-4);
  }
  .group {
    padding: var(--s-5) var(--s-5);
    margin-bottom: var(--s-4);
  }
  .ghead {
    display: flex;
    gap: var(--s-3);
    align-items: center;
    margin-bottom: var(--s-3);
  }
  .spacer {
    flex: 1;
  }
  table {
    table-layout: fixed;
    width: 100%;
  }
  th:nth-child(2) {
    width: 24%;
  }
  th:nth-child(3) {
    width: 11rem;
  }
  th:nth-child(5) {
    width: 11rem;
  }
  td {
    padding: var(--s-2) var(--s-3);
  }
  td a {
    color: var(--text);
    text-decoration: none;
  }
  .num {
    text-align: right;
    font-variant-numeric: tabular-nums;
    width: 3.5rem;
  }
  .act {
    text-align: right;
    white-space: nowrap;
    width: 7rem;
  }
</style>
