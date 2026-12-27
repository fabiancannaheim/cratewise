<script lang="ts">
  // Now and after, side by side, for one question.
  import { ArrowRight } from '@lucide/svelte'
  import type { Question } from './state.svelte'
  let { q, small = false }: { q: Question; small?: boolean } = $props()
  const rows = $derived(q.kind === 'genre' ? [{ label: 'Genre', now: q.now === 'No genre' ? '' : q.now!, next: q.genre! }] : (q.fields ?? []))
</script>

<dl class={{ small }}>
  {#each rows as r (r.label)}
    <dt>{r.label}</dt>
    <dd class="old">{r.now || 'empty'}</dd>
    <ArrowRight size={small ? 14 : 18} color="var(--faint)" />
    <dd class="new">{r.next}</dd>
  {/each}
</dl>

<style>
  dl { display: grid; grid-template-columns: max-content max-content max-content minmax(0, 1fr); align-items: center; gap: 8px 16px; margin: 0; font-size: var(--f-4); }
  dt { font-size: var(--f-2); color: var(--muted); }
  dd { margin: 0; }
  .new { font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .small { font-size: var(--f-3); gap: 4px 12px; }
</style>
