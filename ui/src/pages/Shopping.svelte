<script lang="ts">
  // Songs to get: noted while looking through friends' libraries (M35), and better copies of
  // songs that are there already (M21).
  import { ArrowLeft, ArrowRight, ClipboardCopy, ExternalLink, ShoppingBag, X } from '@lucide/svelte'
  import { api, errorText, type WantedCopy } from '../lib/api'
  import * as f from '../lib/format'
  import type { Wish } from '../lib/friends.svelte'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { href, route } from '../lib/router.svelte'
  import { toast } from '../lib/toast.svelte'
  import EmptyState from '../components/EmptyState.svelte'
  import KeyChip from '../components/KeyChip.svelte'
  import Loading from '../components/Loading.svelte'
  import PageHeader from '../components/PageHeader.svelte'

  let wishes = $state<Wish[] | null>(null)
  let better = $state<WantedCopy[]>([])
  let error = $state<string | null>(null)
  const fromUpgrades = $derived(route.params.get('from') === 'upgrades')
  async function load() {
    error = null
    try {
      const [a, b] = await Promise.all([api.get<Wish[]>('/api/wishlist'), api.get<WantedCopy[]>('/api/upgrades/wanted')])
      better = b
      wishes = a
    } catch (e) {
      error = errorText(e)
    }
  }
  void load()
  // New music may be what was missing.
  $effect(() => whenJobFinishes((j) => { if (['scan', 'analyze', 'find_duplicates', 'apply_actions', 'undo_actions'].includes(j.kind)) void load() }))

  const got = $derived(wishes?.filter((w) => w.have === 'owned') ?? [])
  const open = $derived(wishes?.filter((w) => w.have !== 'owned') ?? [])

  async function change(what: 'remove' | 'restore', ids: number[]): Promise<boolean> {
    try {
      wishes = await api.post<Wish[]>(`/api/wishlist/${what}`, { ids })
      return true
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
      return false
    }
  }
  async function remove(list: Wish[]) {
    const ids = list.map((w) => w.id)
    if (await change('remove', ids))
      toast(`${list.length === 1 ? list[0].title : f.plural(list.length, 'song')} off the list`, { action: { label: 'Undo', run: () => void change('restore', ids) } })
  }
  async function dropBetter(w: WantedCopy) {
    const put = async (wanted: boolean) => {
      try {
        await api.put('/api/upgrades/wanted', { track_ids: [w.id], wanted })
        better = await api.get<WantedCopy[]>('/api/upgrades/wanted')
        return true
      } catch (e) {
        toast(errorText(e), { tone: 'error' })
        return false
      }
    }
    if (await put(false)) toast(`${w.title} off the list`, { action: { label: 'Undo', run: () => void put(true) } })
  }
  const now = (w: WantedCopy) => {
    const kind = (w.ext ?? '').toUpperCase()
    if (w.problems.includes('fake_lossless')) return `${kind} made from an MP3`
    if (w.problems.includes('truncated')) return `${kind}, cut off`
    if (w.problems.includes('dropouts')) return `${kind} with dropouts`
    return `${kind}${!w.is_lossless && w.bitrate_kbps ? ` ${w.bitrate_kbps} kbps` : ''}`
  }
  const toGet = $derived(better.filter((w) => w.found !== 'ready' && w.found !== 'look'))
  const arrived = $derived(better.length - toGet.length)

  async function copy() {
    try {
      await navigator.clipboard.writeText([...open, ...toGet].map((w) => w.text).join('\n') + '\n')
      toast(`Copied ${f.plural(open.length + toGet.length, 'song')}`)
    } catch {
      toast("Couldn't copy to the clipboard.", { tone: 'error' })
    }
  }
</script>

{#snippet song(w: Wish)}
  <li>
    <div class="what">
      <span class="clip"><b>{w.title}</b>{#if w.mix}{' '}<span class="muted">{w.mix}</span>{/if}</span>
      <span class="clip muted">{w.artist}{#if w.from_name}{' · '}seen at {w.from_name}{/if}</span>
      {#if w.have === 'owned_edit'}<span class="small">You have another edit: {w.note}</span>
      {:else if w.have === 'uncertain'}<span class="small">Maybe you have it: {w.note}</span>{/if}
    </div>
    <span class="facts muted num">{#if w.bpm}{f.bpm(w.bpm)}{/if}{#if w.key}<KeyChip code={w.key} size="sm" />{/if}{#if w.duration}{f.duration(w.duration)}{/if}</span>
    {#if w.have !== 'owned'}
      <a class="button" href={w.beatport} target="_blank" rel="noopener noreferrer" title="Search on Beatport: {w.query}">Beatport <ExternalLink size={14} /></a>
      <a class="button" href={w.bandcamp} target="_blank" rel="noopener noreferrer" title="Search on Bandcamp: {w.query}">Bandcamp <ExternalLink size={14} /></a>
    {/if}
    <button class="icon ghost" title="Take off the list" aria-label="Take {w.title} off the list" onclick={() => remove([w])}><X size={17} /></button>
  </li>
{/snippet}

{#snippet copyOf(w: WantedCopy)}
  <li>
    <div class="what">
      <span class="clip"><b>{w.title}</b>{#if w.mix}{' '}<span class="muted">{w.mix}</span>{/if}</span>
      <span class="clip muted">{w.artist ?? 'Unknown artist'}{' · '}you have: {now(w)}</span>
      {#if w.found === 'no'}<span class="small">Another copy is here, but it isn't better. Keep looking.</span>{/if}
    </div>
    <span class="facts muted num">{#if w.bpm}{f.bpm(w.bpm)}{/if}{#if w.key_camelot}<KeyChip code={w.key_camelot} size="sm" />{/if}{#if w.duration_s}{f.duration(w.duration_s)}{/if}</span>
    {#if w.found === 'ready' || w.found === 'look'}
      <a class="button" href="#/upgrades">A better copy is here</a>
    {:else}
      <a class="button" href={w.beatport} target="_blank" rel="noopener noreferrer" title="Search on Beatport: {w.query}">Beatport <ExternalLink size={14} /></a>
      <a class="button" href={w.bandcamp} target="_blank" rel="noopener noreferrer" title="Search on Bandcamp: {w.query}">Bandcamp <ExternalLink size={14} /></a>
    {/if}
    <button class="icon ghost" title="Take off the list" aria-label="Take {w.title} off the list" onclick={() => dropBetter(w)}><X size={17} /></button>
  </li>
{/snippet}

<div class="page">
  <a class="button ghost back" href={fromUpgrades ? '#/upgrades' : '#/friends'}><ArrowLeft size={16} /> {fromUpgrades ? 'Upgrades' : 'Friends'}</a>
  {#if error}
    <PageHeader title="Shopping list" />
    <Loading {error} onretry={load} />
  {:else if !wishes}
    <PageHeader title="Shopping list" />
    <Loading rows={6} />
  {:else if !wishes.length && !better.length}
    <PageHeader title="Shopping list" />
    <EmptyState icon={ShoppingBag} title="Nothing to get yet" text="Add songs you find in a friend's library, or songs you have only in poor quality. They wait here until you get them.">
      <a class="button primary big" href="#/friends">Go to Friends</a>
      <a class="button big" href={href('issues', { kind: 'low_bitrate' })}>Songs in poor quality</a>
    </EmptyState>
  {:else}
    <PageHeader title="Shopping list" subtitle="Songs you'd like to have. Once one is in your library, it moves to the end.">
      {#if open.length || toGet.length}<button class="big" onclick={copy}><ClipboardCopy size={18} /> Copy as text</button>{/if}
    </PageHeader>
    {#if open.length}
      <ul aria-label="To get">{#each open as w (w.id)}{@render song(w)}{/each}</ul>
    {/if}
    {#if better.length}
      <div class="got">
        <h2>Better copies to get</h2>
        {#if arrived}<a class="button primary" href="#/upgrades">{arrived === 1 ? 'A better copy is' : `${f.count(arrived)} better copies are`} here <ArrowRight size={16} /></a>{/if}
      </div>
      <ul aria-label="Better copies to get">{#each better as w (w.id)}{@render copyOf(w)}{/each}</ul>
    {/if}
    {#if got.length}
      <div class="got">
        <h2>You have these now</h2>
        <button onclick={() => remove(got)}>Clear {f.plural(got.length, 'song')}</button>
      </div>
      <ul aria-label="You have these now">{#each got as w (w.id)}{@render song(w)}{/each}</ul>
    {/if}
  {/if}
</div>

<style>
  .back {
    margin: 0 0 var(--s-5) calc(var(--s-5) * -1);
  }
  ul {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  li {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    min-height: var(--row);
    padding: var(--s-3) var(--s-4);
    border-radius: var(--radius);
    content-visibility: auto;
    contain-intrinsic-height: auto var(--row);
  }
  li:hover {
    background: var(--surface-2);
  }
  .what {
    flex: 1;
    display: grid;
    min-width: 0;
  }
  .clip {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .what .muted,
  .small,
  .facts {
    font-size: var(--t-2);
  }
  .small {
    color: var(--warn);
  }
  .facts {
    display: flex;
    align-items: center;
    gap: var(--s-5);
    margin-right: var(--s-4);
  }
  .got {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--s-5);
    margin: var(--s-7) 0 var(--s-3);
  }
  h2 {
    margin: 0;
  }
</style>
