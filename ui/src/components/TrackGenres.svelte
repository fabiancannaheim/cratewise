<script lang="ts">
  // The track's own genres in the drawer: the most specific ones (with where they come
  // from), suggestions to answer, and adding / removing by hand (the user always wins).
  import { Check, ChevronDown, CircleDashed, Plus, Star, Undo2, X } from '@lucide/svelte'
  import { api, errorText } from '../lib/api'
  import { genreChange, SOURCE_NAMES, whyGenre, type GenreFit, type TrackGenreInfo } from '../lib/genres.svelte'
  import { between } from '../lib/games'
  import { href } from '../lib/router.svelte'
  import { toast } from '../lib/toast.svelte'
  import GenrePicker from './GenrePicker.svelte'
  import SomethingOff from './SomethingOff.svelte'
  import Menu, { below, type MenuItem } from './Menu.svelte'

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

  async function verdict(genreId: number, v: 'accepted' | 'rejected' | null, name: string, fit: GenreFit | null = null) {
    const ids = [...new Set([trackId, ...copies])]
    const also = ids.length > 1 ? ` (and ${ids.length - 1} other cop${ids.length === 2 ? 'y' : 'ies'})` : ''
    const how = fit === 'core' ? `A typical ${name}` : fit === 'borderline' ? `Borderline ${name}` : `Close, but not ${name}`
    const msg = fit ? `${how}${also}.` : v === 'accepted' ? `Genre ${name} added${also}.` : v === 'rejected' ? `Not ${name}${also}.` : `${name}: back to automatic${also}.`
    await genreChange(() => api.put('/api/tracks/genres', { track_ids: ids, genre_id: genreId, verdict: v, fit }), msg)
    await load(trackId)
  }

  const part = (share: number) => (share === 0.5 ? 'half' : share > 0.5 ? 'mostly' : share > 0.18 ? 'some' : 'a touch')
  const place = $derived.by(() => {
    const two = info?.genres.filter((g) => g.share) ?? []
    return two.length === 2 ? between(two[0].name, two[1].name, two[0].share!) : ''
  })

  const own = $derived(info?.genres.some((g) => g.sources.some((s) => s.source === 'user')) ?? false)
  const world = $derived(['tag', 'discogs'].map((source) => ({ source, words: info?.public.filter((p) => p.source === source) ?? [] })).filter((w) => w.words.length))

  let menu = $state<{ x: number; y: number; items: MenuItem[] } | null>(null)
  const openMenu = (e: MouseEvent, id: number, name: string) =>
    (menu = {
      ...below(e),
      items: [
        { label: 'A typical example', icon: Star, onclick: () => verdict(id, 'accepted', name, 'core') },
        { label: 'Yes, it is one', icon: Check, onclick: () => verdict(id, 'accepted', name) },
        { label: 'Borderline', icon: CircleDashed, onclick: () => verdict(id, 'accepted', name, 'borderline') },
        'separator',
        { label: 'Close, but not it', icon: X, onclick: () => verdict(id, 'rejected', name, 'near') },
        { label: 'Not at all', icon: X, onclick: () => verdict(id, 'rejected', name) },
      ],
    })

  function from(s: { source: string; raw_name: string | null }): string {
    const name = SOURCE_NAMES[s.source] ?? s.source
    return s.raw_name ? `${name}: “${s.raw_name}”` : name
  }
</script>

{#if info}
  <div class="genres">
    {#each info.genres as g (g.id)}
      {@const mine = g.sources.some((s) => s.source === 'user')}
      <span class={["chip", { borrowed: !mine }]} title={`${g.path.join(' › ')} · from ${g.sources.map(from).join(', ')}`}>
        <a href={href('genres', { g: g.id })}>{g.name}</a>
        {#if mine}<span class="you">You</span>{:else}<button class="icon tiny" aria-label={`Yes, it is ${g.name}`} title="Borrowed from the file or Discogs. Yes, I call it that too" onclick={() => verdict(g.id, 'accepted', g.name)}><Check size={11} /></button>{/if}
        {#if g.fit === 'core'}<span class="you" title="You called it a typical example">typical</span>{:else if g.fit === 'borderline'}<span class="you" title="You called it borderline">borderline</span>{:else if g.share}<span class="you" title="You put it between two genres: {place}">{part(g.share)}</span>{/if}
        <button class="icon tiny" aria-label={`How well it fits ${g.name}`} title="How well does it fit?" onclick={(e) => openMenu(e, g.id, g.name)}><ChevronDown size={11} /></button>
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
      <SomethingOff song={trackId} genres={info.genres} />
    {/if}
  </div>
  {#each info.suggestions as s (s.id + s.source)}
    <div class="sugg small">
      <span class="dotted">{s.name}?</span>
      <span class="faint">{whyGenre(s)}</span>
      <button class="small" onclick={() => verdict(s.id, 'accepted', s.name)}><Check size={12} /> Yes</button>
      <button class="small" onclick={() => verdict(s.id, 'rejected', s.name)}><X size={12} /> No</button>
    </div>
  {/each}
  {#if info.rejected.length}
    <div class="faint small rej">
      Not:
      {#each info.rejected as r (r.id)}
        <span>{r.name}{#if r.fit === 'near'}{' '}(close){/if} <button class="icon tiny" aria-label={`Take back “not ${r.name}”`} title="Take back" onclick={() => verdict(r.id, null, r.name)}><Undo2 size={11} /></button></span>
      {/each}
    </div>
  {/if}
  {#if own && world.length}
    <div class="faint small rej">
      The world says:
      {#each world as w (w.source)}
        <span>{#each w.words as p, i (p.raw)}{i ? ', ' : ''}{p.raw}{#each p.genres.filter((x) => !info!.genres.some((y) => y.id === x.id)) as x (x.id)}{' '}<button class="icon tiny" aria-label={`Call it ${x.name} too`} title={`Call it ${x.name} too`} onclick={() => verdict(x.id, 'accepted', x.name)}><Plus size={11} /></button>{/each}{/each} ({SOURCE_NAMES[w.source] ?? w.source})</span>
      {/each}
    </div>
  {/if}
{/if}
{#if menu}<Menu {...menu} onclose={() => (menu = null)} />{/if}

<style>
  .genres {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-2);
    align-items: center;
  }
  .chip {
    display: inline-flex;
    align-items: center;
    gap: var(--s-1);
    padding: var(--s-1) var(--s-1) var(--s-1) var(--s-4);
    border-radius: var(--r-full);
    background: var(--surface-3);
    font-size: var(--t-2);
  }
  .borrowed {
    outline: 1px dashed var(--border-strong);
    outline-offset: -1px;
    background: none;
  }
  .chip a {
    color: var(--text);
    text-decoration: none;
  }
  .borrowed a {
    color: var(--muted);
  }
  .chip a:hover {
    text-decoration: underline;
  }
  .you {
    font-size: var(--t-2);
    color: var(--accent-hover); /* the accent itself is too pale on this grey (light theme) */
  }
  .tiny {
    width: 1.3rem;
    height: 1.3rem;
  }
  .add {
    padding: var(--s-1) var(--s-3);
  }
  .pick {
    width: 15rem;
  }
  .sugg {
    display: flex;
    flex-wrap: wrap;
    white-space: nowrap;
    gap: var(--s-3);
    align-items: center;
    margin-top: var(--s-3);
  }
  .dotted {
    border: 1px dashed var(--border-strong, var(--faint));
    border-radius: var(--r-full);
    padding: 0 var(--s-3);
  }
  .rej {
    margin-top: var(--s-2);
    display: flex;
    gap: var(--s-3);
    align-items: center;
    flex-wrap: wrap;
  }
</style>
