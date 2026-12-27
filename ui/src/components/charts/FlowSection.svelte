<script lang="ts">
  // The set flow on a playlist's page: folds away, and can be read as a table.
  import { ChartColumn, Table2 } from '@lucide/svelte'
  import { showKey } from '../../lib/keys'
  import Section from '../Section.svelte'
  import SetFlow, { type FlowPoint } from './SetFlow.svelte'

  let { points, onpick }: { points: FlowPoint[]; onpick: (p: FlowPoint) => void } = $props()
  let table = $state(false)
</script>

{#if points.some((p) => p.bpm !== null || p.energy !== null)}
  <Section id="playlist.flow" title="Set flow">
    {#snippet actions()}
      <button class="icon" title={table ? 'Show as chart' : 'Show as table'} aria-label={table ? 'Show as chart' : 'Show as table'} aria-pressed={table} onclick={() => (table = !table)}>
        {#if table}<ChartColumn size={16} />{:else}<Table2 size={16} />{/if}
      </button>
    {/snippet}
    {#if table}
      <!-- svelte-ignore a11y_no_noninteractive_tabindex (it scrolls) -->
      <div class="table" role="region" aria-label="Set flow as a table" tabindex="0">
        <table class="plain">
          <thead><tr><th>#</th><th>Song</th><th>BPM</th><th>Key</th><th>Energy</th></tr></thead>
          <tbody>
            {#each points as p (p.position)}
              <tr><td class="num">{p.position + 1}</td><td>{p.label}</td><td class="num">{p.bpm !== null ? Math.round(p.bpm) : '–'}</td><td>{p.key ? showKey(p.key) : '–'}</td><td class="num">{p.energy !== null ? (p.energy * 10).toFixed(1) : '–'}</td></tr>
            {/each}
          </tbody>
        </table>
      </div>
    {:else}
      <SetFlow {points} {onpick} />
    {/if}
  </Section>
{/if}

<style>
  .table {
    max-height: 320px;
    overflow: auto;
  }
</style>
