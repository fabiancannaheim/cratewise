<script lang="ts">
  import { navigate, route } from '../lib/router.svelte'
  const versions = $derived(route.params.get('view') === 'versions')
</script>

<h1>Studio</h1>
<div class="seg" role="group" aria-label="Compare my track with">
  <button aria-pressed={!versions} onclick={() => navigate('studio')}>References</button>
  <button aria-pressed={versions} onclick={() => navigate('studio', { view: 'versions' })}>Its versions</button>
</div>

<style>
  h1 {
    margin: 0;
  }
  .seg {
    align-self: start;
  }
</style>
