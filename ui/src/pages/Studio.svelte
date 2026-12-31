<script lang="ts">
  // For producers: an own track beside finished songs (S3), or beside its own earlier versions (S4).
  import { route } from '../lib/router.svelte'
  import References from '../components/References.svelte'
  import Versions from '../components/Versions.svelte'
</script>

{#if route.params.get('view') === 'versions'}<Versions />{:else}<References />{/if}
