<script lang="ts">
  import { Volume1, Volume2, VolumeX } from '@lucide/svelte'
  import { player, setVolume, toggleMute } from '../lib/player.svelte'
  const level = $derived(player.muted ? 0 : player.volume)
</script>

<div class="volume">
  <button class="icon" title={player.muted ? 'Unmute' : 'Mute'} aria-label="Mute" aria-pressed={player.muted} onclick={toggleMute}>
    {#if level === 0}<VolumeX size={16} />{:else if level < 0.5}<Volume1 size={16} />{:else}<Volume2 size={16} />{/if}
  </button>
  <input
    type="range"
    min="0"
    max="1"
    step="0.01"
    value={level}
    oninput={(e) => setVolume(Number((e.target as HTMLInputElement).value))}
    aria-label="Volume"
    style:--v="{level * 100}%"
  />
</div>

<style>
  .volume {
    display: flex;
    align-items: center;
  }
  input {
    appearance: none;
    width: 76px;
    height: 18px;
    min-height: 0;
    padding: 0;
    border: 0;
    background: none;
    cursor: pointer;
  }
  input::-webkit-slider-runnable-track {
    height: 3px;
    border-radius: var(--radius-sm);
    background: linear-gradient(90deg, var(--text) var(--v), var(--surface-4) var(--v));
  }
  input::-webkit-slider-thumb {
    appearance: none;
    width: 11px;
    height: 11px;
    margin-top: calc(var(--s-2) * -1);
    border-radius: 50%;
    background: var(--text);
  }
  input::-moz-range-track {
    height: 3px;
    border-radius: var(--radius-sm);
    background: linear-gradient(90deg, var(--text) var(--v), var(--surface-4) var(--v));
  }
  input::-moz-range-thumb {
    width: 11px;
    height: 11px;
    border: 0;
    border-radius: 50%;
    background: var(--text);
  }
  input:focus {
    outline: none;
  }
  input:focus-visible {
    outline: 2px solid var(--accent);
    border-radius: var(--radius-sm);
  }
</style>
