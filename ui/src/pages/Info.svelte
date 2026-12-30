<script lang="ts">
  // "Song info" (D-133): everything that finds out facts about the songs, in one place. Keys and switches stay in Settings.
  import { ArrowRight, Settings } from '@lucide/svelte'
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
  <section class="trust">
    <div>
      <h2>How good are the attributes?</h2>
      <p class="muted">Dark, melodic, syncopated: where each one comes from, for how many songs it is known, and how often it hears what you hear.</p>
    </div>
    <a class="button" href={href('trust')}>Look and listen <ArrowRight size={16} /></a>
  </section>
  <Filled here />
</div>

<style>
  section { margin-bottom: var(--s-8); }
  .trust {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--s-6);
    padding: var(--s-6);
    border-radius: var(--radius-lg);
    background: var(--surface);
  }
  .trust h2 { margin-bottom: var(--s-2); }
  .trust p { margin: 0; }
  h2 {
    margin: 0 0 var(--s-5);
    font-size: var(--t-4);
  }
</style>
