<script lang="ts">
  // File format; lossless formats get a little colour, lossy ones stay quiet.
  let { ext, lossless }: { ext: string | null | undefined; lossless: number | null | undefined } = $props()
</script>

{#if ext}
  <span class={['fmt', { lossless: !!lossless }]} title={lossless ? 'Lossless' : 'Lossy (compressed)'}
    >{ext.toUpperCase()}</span
  >
{/if}

<style>
  .fmt {
    display: inline-block;
    font-size: 0.7rem;
    font-weight: 650;
    letter-spacing: 0.03em;
    padding: 0 0.35rem;
    line-height: 1.6;
    border-radius: var(--radius-sm);
    color: var(--muted);
    background: var(--surface-3);
  }
  .lossless {
    color: var(--accent);
    background: var(--accent-soft);
  }
</style>
