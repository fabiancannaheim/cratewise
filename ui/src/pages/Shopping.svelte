<script lang="ts">
  // Songs to get, noted while looking through friends' libraries (M35).
  import { ArrowLeft, ClipboardCopy, ExternalLink, ShoppingBag, X } from '@lucide/svelte'
  import { api, errorText } from '../lib/api'
  import * as f from '../lib/format'
  import type { Wish } from '../lib/friends.svelte'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { toast } from '../lib/toast.svelte'
  import EmptyState from '../components/EmptyState.svelte'
  import KeyChip from '../components/KeyChip.svelte'
  import Loading from '../components/Loading.svelte'
  import PageHeader from '../components/PageHeader.svelte'

  let wishes = $state<Wish[] | null>(null)
  let error = $state<string | null>(null)
  async function load() {
    error = null
    try {
      wishes = await api.get<Wish[]>('/api/wishlist')
    } catch (e) {
      error = errorText(e)
    }
  }
  void load()
  // New music may be what was missing.
  $effect(() => whenJobFinishes((j) => { if (['scan', 'analyze'].includes(j.kind)) void load() }))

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
  async function copy() {
    try {
      await navigator.clipboard.writeText(open.map((w) => w.text).join('\n') + '\n')
      toast(`Copied ${f.plural(open.length, 'song')}`)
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

<div class="page">
  <a class="button ghost back" href="#/friends"><ArrowLeft size={16} /> Friends</a>
  {#if error}
    <PageHeader title="Shopping list" />
    <Loading {error} onretry={load} />
  {:else if !wishes}
    <PageHeader title="Shopping list" />
    <Loading rows={6} />
  {:else if !wishes.length}
    <PageHeader title="Shopping list" />
    <EmptyState icon={ShoppingBag} title="Nothing to get yet" text="Look through a friend's library and add the songs you'd like to have. They wait here until you buy them.">
      <a class="button primary big" href="#/friends">Go to Friends</a>
    </EmptyState>
  {:else}
    <PageHeader title="Shopping list" subtitle="Songs you'd like to have. Once one is in your library, it moves to the end.">
      {#if open.length}<button class="big" onclick={copy}><ClipboardCopy size={18} /> Copy as text</button>{/if}
    </PageHeader>
    {#if open.length}
      <ul aria-label="To get">{#each open as w (w.id)}{@render song(w)}{/each}</ul>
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
