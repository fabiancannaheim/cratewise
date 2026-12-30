<script lang="ts">
  // "Song info" (D-133): everything that finds out facts about the songs, in one place. Keys and switches stay in Settings.
  import { Settings } from '@lucide/svelte'
  import { href } from '../lib/router.svelte'
  import Filled from '../components/Filled.svelte'
  import PageHeader from '../components/PageHeader.svelte'
  import Sources from '../components/Sources.svelte'
</script>

<div class="page">
  <PageHeader title="Song info" subtitle="Where the facts about your songs come from. What is found stays in Cratewise; your files aren’t changed.">
    <a class="button" href={href('settings', { to: 'online' })}><Settings size={16} /> Accounts and settings</a>
  </PageHeader>
  <section>
    <h2>From the internet</h2>
    <Sources show="online" />
  </section>
  <section>
    <h2>By listening, on this computer</h2>
    <Sources show="listen" />
  </section>
  <Filled here />
</div>

<style>
  section { margin-bottom: var(--s-8); }
  h2 {
    margin: 0 0 var(--s-5);
    font-size: var(--t-4);
  }
</style>
