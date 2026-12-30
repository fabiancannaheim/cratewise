<script lang="ts">
  // "In the world's words" on a genre's page (D-128): where one of my own genres is found in shops and by friends.
  // Cratewise suggests, I confirm. A genre with a public name needs nothing.
  import { Check, Pencil } from '@lucide/svelte'
  import { api } from '../lib/api'
  import { genreChange, genreState, type GenreAddress } from '../lib/genres.svelte'
  import { href } from '../lib/router.svelte'
  import GenrePicker from './GenrePicker.svelte'
  import RankedBars from './charts/RankedBars.svelte'

  let { id, name, address }: { id: number; name: string; address: GenreAddress } = $props()
  type Kind = NonNullable<GenreAddress['kind']>
  const KINDS: [Kind, string][] = [['kind_of', 'A kind of'], ['mix', 'A mix of two'], ['same', 'The same as'], ['mine', 'Only mine']]

  let edit = $state<Kind | null>(null)
  let first = $state<string | null>(null)
  let busy = $state(false)
  const unknown = $derived(genreState.tree?.nodes.filter((n) => !n.known || n.name === first).map((n) => n.id) ?? [])

  const say = (kind: Kind | null, names: string[]) => (kind === 'same' ? `The same as ${names[0]}.` : kind === 'kind_of' ? `A kind of ${names[0]}.` : kind === 'mix' ? `Between ${names[0]} and ${names[1]}.` : 'Only yours. Nobody else has a word for it.')
  async function put(kind: Kind, names: string[]) {
    busy = true
    await genreChange(() => api.put(`/api/genres/${id}/address`, { kind, names }), `${name}: ${say(kind, names)}`)
    busy = false
    edit = first = null
  }
  function choose(kind: Kind) {
    first = null
    if (kind === 'mine') void put('mine', [])
    else edit = kind
  }
  function pick(n: string) {
    if (edit === 'mix' && !first) first = n
    else if (edit) void put(edit, first ? [first, n] : [n])
  }
  const total = $derived(address.world.reduce((n, w) => n + w.songs, 0))
</script>

<section aria-label="In the world’s words">
  <h3>In the world’s words</h3>
  {#if edit}
    <div class="kinds" role="group" aria-label="How others would find it">
      {#each KINDS as [kind, label] (kind)}<button aria-pressed={edit === kind} disabled={busy} onclick={() => choose(kind)}>{label}</button>{/each}
    </div>
    {#if first}<p>Between {first} and …</p>{/if}
    {#key first}<GenrePicker label="A genre others know" placeholder={first ? 'And the other one…' : 'A genre others know…'} exclude={unknown} autofocus onpick={(g) => pick(g.name)} />{/key}
    <button class="ghost" onclick={() => (edit = first = null)}>Cancel</button>
  {:else if address.kind}
    <p>{address.by === 'name' ? (address.names[0] === name ? `${name} is a name others know. Shops and friends find it.` : `Others call it ${address.names[0]}.`) : say(address.kind, address.names)}
      <button class="icon" aria-label="Change what others call it" title="Change" onclick={() => (edit = address.kind)}><Pencil size={14} /></button></p>
  {:else}
    <p>
      {name} is your own word.
      {#if address.hint}Others would look under {address.hint.names.join(' and ')}{#if address.hint.of}: {address.hint.songs} of {address.hint.of} of your songs are sold there{/if}. Is it…{/if}
    </p>
    <div class="kinds">
      {#if address.hint}{@const h = address.hint}<button class="primary" disabled={busy} onclick={() => put(h.kind, h.names)}><Check size={15} /> {h.kind === 'mix' ? `Between ${h.names[0]} and ${h.names[1]}` : `A kind of ${h.names[0]}`}</button>{/if}
      <button disabled={busy} onclick={() => (edit = 'kind_of')}>Something else</button>
      <button class="ghost" disabled={busy} onclick={() => put('mine', [])}>Only mine</button>
    </div>
  {/if}
  {#if address.world.length}
    <h4>The songs you put here, as others call them</h4>
    <RankedBars data={address.world.slice(0, 5).map((w) => ({ value: w.name, n: w.songs }))} {total} link={(v) => href('genres', { g: address.world.find((w) => w.name === v)!.id })} />
  {/if}
</section>

<style>
  h3 {
    margin: 0 0 var(--s-3);
    font-size: var(--t-3);
  }
  h4 {
    margin: var(--s-5) 0 var(--s-3);
    font-size: var(--t-2);
    font-weight: 400;
    color: var(--muted);
  }
  p {
    margin: 0 0 var(--s-3);
  }
  .kinds {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-3);
    margin-bottom: var(--s-4);
  }
</style>
