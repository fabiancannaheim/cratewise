<script lang="ts">
  // What a DJ asks first about a song: tempo, key, energy, and its genre.
  import { bpm, feel } from '../lib/format'
  import type { Playing } from '../lib/player.svelte'
  import EnergyMeter from './EnergyMeter.svelte'
  import KeyChip from './KeyChip.svelte'

  let { song, genre = null }: { song: Playing; genre?: string | null } = $props()
</script>

<div class="facts">
  {#if song.bpm}<span class="num"><strong>{bpm(song.bpm)}</strong> BPM</span>{/if}
  <KeyChip code={song.key_camelot} />
  {#if song.energy != null}<span class="energy"><EnergyMeter value={song.energy} /> {feel(song.energy)}</span>{/if}
  {#if genre}<span class="clip">{genre}</span>{/if}
</div>

<style>
  .facts {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-3) var(--s-6);
    color: var(--muted);
  }
  strong {
    color: var(--text);
    font-weight: 600;
  }
  .energy {
    display: inline-flex;
    align-items: center;
    gap: var(--s-4);
  }
</style>
