<script lang="ts">
  // File format; lossless formats stand out a little, lossy ones stay quiet.
  let { ext, lossless }: { ext: string | null | undefined; lossless: number | null | undefined } = $props()
</script>

{#if ext}
  <span class={['fmt', { lossless: !!lossless }]} title={lossless ? 'Lossless' : 'Lossy (compressed)'}
    >{ext.toUpperCase()}</span
  >
{/if}

<style>
  .fmt {
    color: var(--muted);
  }
  .lossless {
    font-weight: 600;
    color: var(--text);
  }
</style>
