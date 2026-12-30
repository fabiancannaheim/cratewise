<script lang="ts">
  // Settings → "Your edits and found details": how many values each source supplied,
  // and a way to forget all of one source at once (R11). Files are never touched.
  import { ask } from '../lib/ask.svelte'
  import { onMount } from 'svelte'
  import { api, errorText } from '../lib/api'
  import { refreshCounts } from '../lib/counts.svelte'
  import { date } from '../lib/format'
  import { toast } from '../lib/toast.svelte'
  import { announceEdit, sourceName, type SourceCount } from '../lib/values'

  let rows = $state<SourceCount[]>([])
  let loaded = $state(false)

  async function load() {
    try {
      rows = await api.get<SourceCount[]>('/api/value-sources')
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    } finally {
      loaded = true
    }
  }
  onMount(load)

  async function forget(r: SourceCount) {
    const question =
      r.source === 'user'
        ? `Remove all ${r.n.toLocaleString()} of your own edits? The songs show their tags again. This can't be undone.`
        : `Forget all ${r.n.toLocaleString()} values from ${sourceName(r.source)}, including the ones you accepted?`
    if (!(await ask({ title: r.source === 'user' ? 'Remove your own edits?' : `Forget ${sourceName(r.source)}?`, text: question, action: r.source === 'user' ? 'Remove edits' : 'Forget values', danger: true }))) return
    try {
      const { removed } = await api.del<{ removed: number }>(`/api/value-sources/${encodeURIComponent(r.source)}`)
      toast(`Removed ${removed.toLocaleString()} values from ${sourceName(r.source)}.`)
      announceEdit()
      refreshCounts()
      await load()
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }
</script>

{#if loaded && !rows.length}
  <p class="muted small">Nothing yet. Change a detail beside a song in the Library, or accept suggestions under Your ear.</p>
{:else}
  <table class="plain">
    <thead>
      <tr><th>Source</th><th class="num">Values</th><th class="num">Songs</th><th class="num">To review</th><th>Latest</th><th><span class="sr-only">Forget</span></th></tr>
    </thead>
    <tbody>
      {#each rows as r (r.source)}
        <tr>
          <td>{r.source === 'user' ? 'Your own edits' : sourceName(r.source)}</td>
          <td class="num">{r.n.toLocaleString()}</td>
          <td class="num">{r.tracks.toLocaleString()}</td>
          <td class="num">{r.review ? r.review.toLocaleString() : '–'}</td>
          <td class="muted">{date(r.latest)}</td>
          <td class="right"><button class="small danger" onclick={() => forget(r)}>{r.source === 'user' ? 'Remove all…' : 'Forget…'}</button></td>
        </tr>
      {/each}
    </tbody>
  </table>
{/if}

<style>
  table {
    width: 100%;
  }
  .num {
    text-align: right;
  }
  .right {
    text-align: right;
  }
</style>
