<script lang="ts">
  // The four things a DJ asks first, in words and numbers.
  import EnergyMeter from '../../src/components/EnergyMeter.svelte'
  import KeyChip from '../../src/components/KeyChip.svelte'
  import { feel, type Song } from './state.svelte'
  let { song, big = false, genre = true }: { song: Song; big?: boolean; genre?: boolean } = $props()
</script>

<div class={{ facts: true, big }}>
  <span class="num"><b>{Math.round(song.bpm * 10) / 10}</b> BPM</span>
  <KeyChip code={song.key} />
  <span class="e"><EnergyMeter value={song.energy} /> {feel(song.energy)}</span>
  {#if genre && song.genre}<span>{song.genre}</span>{/if}
</div>

<style>
  .facts { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 18px; font-size: var(--f-2); color: var(--muted); }
  .big { font-size: var(--f-3); }
  b { color: var(--text); font-weight: 600; }
  .e { display: inline-flex; gap: 8px; align-items: center; }
</style>
