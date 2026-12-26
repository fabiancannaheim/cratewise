<script lang="ts">
  // Quality verdict as a quiet icon (grey tick when fine), label on hover; problems
  // in colour. `label` also shows the word next to the icon.
  import { CircleCheck, CircleHelp, OctagonX, TriangleAlert } from '@lucide/svelte'
  import { VERDICTS } from '../lib/format'

  let {
    verdict,
    label = false,
    size = 15,
  }: { verdict: string | null | undefined; label?: boolean; size?: number } = $props()
  const v = $derived(verdict ? VERDICTS[verdict] : null)
</script>

{#if verdict && v}
  <span class={['q', `tone-${v.tone}`, { fine: verdict === 'ok' }]} title="{v.label}: {v.help}">
    {#if verdict === 'ok'}<CircleCheck {size} />{:else if v.tone === 'bad'}<OctagonX {size} />{:else if v.tone === 'warn'}<TriangleAlert
        {size}
      />{:else}<CircleHelp {size} />{/if}
    {#if label}<span>{v.label}</span>{/if}
  </span>
{/if}

<style>
  .q {
    display: inline-flex;
    align-items: center;
    gap: var(--s-2);
    vertical-align: middle;
  }
  .fine {
    color: var(--faint);
  }
</style>
