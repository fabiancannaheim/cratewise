<script lang="ts">
  // The player bar: only there while a track is loaded, and not when the Library's deck
  // already shows that track with its big waveform.
  // Keys: Space play / pause, ← / → 10 s back / forward (Shift: 30 s).
  import { ChevronUp, X } from '@lucide/svelte'
  import { duration } from '../lib/format'
  import { currentTime, player, seek, skip, stop, toggle } from '../lib/player.svelte'
  import { quarantine } from '../lib/quarantine.svelte'
  import { navigate, route } from '../lib/router.svelte'
  import { overlayOpen, ui } from '../lib/ui.svelte'
  import Artwork from './Artwork.svelte'
  import EnergyMeter from './EnergyMeter.svelte'
  import KeyChip from './KeyChip.svelte'
  import Transport from './Transport.svelte'
  import Volume from './Volume.svelte'
  import Waveform from './Waveform.svelte'
  import CueMarks from './cues/CueMarks.svelte'

  const t = $derived(player.track)

  function keydown(e: KeyboardEvent) {
    if (!player.track || e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey) return
    if (quarantine.stage !== 'closed' || overlayOpen() || route.page === 'cues') return // that page has its own keys
    const target = e.target as HTMLElement
    if (target.closest('input, textarea, [contenteditable]')) return
    if (e.key === ' ') {
      if (target.closest('button, a, summary, [role="slider"], [role="button"]')) return // they handle Space themselves
      if (route.page === 'duplicates') return // Space plays the keeper there
      toggle()
    } else if (e.key === 'ArrowRight' && !target.closest('[role="slider"]')) skip(e.shiftKey ? 30 : 10)
    else if (e.key === 'ArrowLeft' && !target.closest('[role="slider"]')) skip(e.shiftKey ? -30 : -10)
    else return
    e.preventDefault()
  }

  function openDeck() {
    if (!t) return
    const p = new URLSearchParams(route.page === 'library' ? route.params : undefined)
    p.set('track', String(t.id))
    navigate('library', p)
  }
</script>

<svelte:window onkeydown={keydown} />

{#if t && ui.deck !== t.id}
  <footer>
    <button class="now" onclick={openDeck} title="Show in the Library">
      <Artwork trackId={t.id} size={48} seed={t.artist} radius="var(--radius-sm)" />
      <span class="names">
        <strong class="clip">{t.title ?? 'Untitled'}{#if t.mix}{' '}<span class="muted">{t.mix}</span>{/if}</strong>
        <span class="clip muted">{t.artist ?? 'Unknown artist'}</span>
      </span>
      <ChevronUp size={14} />
    </button>
    <Transport />
    <span class="time num">{duration(player.time)}</span>
    {#if player.error}
      <p class="error clip" title={player.error}>{player.error}</p>
    {:else}
      <CueMarks trackId={t.id} duration={player.duration}>
        <Waveform trackId={t.id} duration={player.duration} position={player.time} getPosition={currentTime} animate={player.playing} onseek={seek} height={46} />
      </CueMarks>
    {/if}
    <span class="time num muted">{duration(player.duration)}</span>
    <div class="facts">
      {#if t.bpm}<span class="num"><strong>{t.bpm.toFixed(1)}</strong> BPM</span>{/if}
      <KeyChip code={t.key_camelot} />
      <EnergyMeter value={t.energy} />
    </div>
    <Volume />
    <button class="icon" title="Close the player" aria-label="Close player" onclick={stop}><X size={16} /></button>
  </footer>
{/if}

<style>
  footer {
    grid-column: 3;
    display: grid;
    grid-template-columns: minmax(180px, 250px) auto auto minmax(120px, 1fr) auto auto auto auto;
    gap: var(--s-5);
    align-items: center;
    height: var(--player);
    padding: 0 var(--s-5) 0 var(--s-4);
    background: var(--surface-2);
    border-top: 1px solid var(--border-strong);
    animation: cw-rise var(--slow) var(--ease);
  }
  .now {
    height: 52px;
    padding: 0;
    gap: var(--s-5);
    justify-content: flex-start;
    background: none;
    text-align: left;
    font-weight: 400;
    min-width: 0;
  }
  .now > :global(svg) {
    color: var(--faint);
  }
  .now:hover:not(:disabled) {
    background: var(--surface-3);
  }
  .names {
    flex: 1;
    min-width: 0;
    display: grid;
    gap: var(--s-1);
  }
  .names strong {
    font-weight: 600;
  }
  .names strong span {
    font-weight: 400;
  }
  .time {
    min-width: 32px;
    text-align: center;
  }
  .error {
    margin: 0;
  }
  .facts {
    display: flex;
    align-items: center;
    gap: var(--s-5);
    color: var(--muted);
  }
  .facts strong {
    color: var(--text);
  }
  @media (max-width: 1180px) {
    .facts {
      display: none;
    }
  }
</style>
