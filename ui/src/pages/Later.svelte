<script lang="ts">
  let { page }: { page: string } = $props()

  const text: Record<string, { title: string; body: string }> = {
    duplicates: {
      title: 'Duplicates',
      body: 'Finding duplicates and choosing which copy to keep comes with the next milestone (cleanup).',
    },
    issues: {
      title: 'Issues',
      body: 'The list of problems (fake lossless, missing tags, broken files …) comes with the cleanup milestone. Until then the Library can filter by quality.',
    },
    history: {
      title: 'History',
      body: 'Every change Cratewise makes to files will be listed here, with undo. Nothing has been changed so far.',
    },
  }
  const t = $derived(text[page])
</script>

<div class="page">
  <h1>{t.title}</h1>
  <p class="muted">{t.body}</p>
  {#if page === 'issues'}
    <p><a href="#/library?verdict=fake_lossless,suspicious,low_bitrate">Show tracks with quality problems</a></p>
  {/if}
</div>
