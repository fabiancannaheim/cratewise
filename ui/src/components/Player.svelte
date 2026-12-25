<script lang="ts">
  import { overlayOpen } from '../lib/ui.svelte'
  // The bottom player: artwork, track, transport, waveform with position, volume.
  // Keys: Space play / pause, ← / → 10 s back / forward (Shift: 30 s).
  import { Pause, Play, SkipBack, SkipForward, Volume1, Volume2, VolumeX, X, LoaderCircle } from '@lucide/svelte'
  import { duration } from '../lib/format'
  import {
    currentTime,
    next,
    player,
    previous,
    seek,
    setVolume,
    skip,
    stop,
    toggle,
    toggleMute,
  } from '../lib/player.svelte'
  import { quarantine } from '../lib/quarantine.svelte'
  import { route } from '../lib/router.svelte'
  import Artwork from './Artwork.svelte'
  import KeyChip from './KeyChip.svelte'
  import Waveform from './Waveform.svelte'

  const t = $derived(player.track)
  let glow = $state<string | null>(null)

  $effect(() => {
    void t?.id
    glow = null
  })

  /** A colour from the cover for the player's background glow. */
  function pickColour(img: HTMLImageElement) {
    try {
      const c = document.createElement('canvas')
      c.width = c.height = 12
      const ctx = c.getContext('2d', { willReadFrequently: true })!
      ctx.drawImage(img, 0, 0, 12, 12)
      const d = ctx.getImageData(0, 0, 12, 12).data
      let r = 0, g = 0, b = 0, w = 0 // prettier-ignore
      for (let i = 0; i < d.length; i += 4) {
        const max = Math.max(d[i], d[i + 1], d[i + 2])
        const min = Math.min(d[i], d[i + 1], d[i + 2])
        const weight = 0.05 + (max - min) / 255 // colourful pixels count more than grey ones
        r += d[i] * weight
        g += d[i + 1] * weight
        b += d[i + 2] * weight
        w += weight
      }
      glow = `rgb(${Math.round(r / w)} ${Math.round(g / w)} ${Math.round(b / w)})`
    } catch {
      glow = null
    }
  }

  function keydown(e: KeyboardEvent) {
    if (!player.track || e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey) return
    if (quarantine.stage !== 'closed' || overlayOpen()) return
    const target = e.target as HTMLElement
    if (target.closest('input, select, textarea, [contenteditable]')) return
    if (e.key === ' ') {
      if (target.closest('button, a, [role="slider"]')) return // they handle Space themselves
      if (route.page === 'duplicates') return // Space plays the keeper there
      toggle()
    } else if (e.key === 'ArrowRight' && !target.closest('[role="slider"]')) skip(e.shiftKey ? 30 : 10)
    else if (e.key === 'ArrowLeft' && !target.closest('[role="slider"]')) skip(e.shiftKey ? -30 : -10)
    else return
    e.preventDefault()
  }

  const volumeIcon = $derived(player.muted || player.volume === 0 ? 'off' : player.volume < 0.5 ? 'low' : 'high')
</script>

<svelte:window onkeydown={keydown} />

<footer class={{ empty: !t }} style:--glow={glow ?? 'transparent'}>
  {#if t}
    <div class="now">
      <Artwork trackId={t.id} size={48} seed={t.artist} onload={pickColour} />
      <div class="names">
        <div class="title" title="{t.title ?? ''}{t.mix ? ` (${t.mix})` : ''}">
          {t.title ?? 'Untitled'}{#if t.mix}<span class="mix">({t.mix})</span>{/if}
        </div>
        <div class="artist">{t.artist ?? 'Unknown artist'}</div>
      </div>
      <div class="chips">
        {#if t.bpm}<span class="bpm num" title="Tempo">{t.bpm.toFixed(t.bpm % 1 ? 1 : 0)} <small>BPM</small></span>{/if}
        <KeyChip code={t.key_camelot} />
      </div>
    </div>

    <div class="transport">
      <button class="icon" title="Previous (back to start)" aria-label="Previous" onclick={previous}>
        <SkipBack size={18} fill="currentColor" />
      </button>
      <button class="playpause" title="Play / pause (Space)" aria-label={player.playing ? 'Pause' : 'Play'} onclick={toggle}>
        {#if player.loading && !player.error}
          <LoaderCircle size={20} class="spin" />
        {:else if player.playing}
          <Pause size={20} fill="currentColor" />
        {:else}
          <Play size={20} fill="currentColor" style="margin-left: 2px" />
        {/if}
      </button>
      <button class="icon" title="Next in the list" aria-label="Next" disabled={!player.hasNext} onclick={next}>
        <SkipForward size={18} fill="currentColor" />
      </button>
    </div>

    <div class="timeline">
      <span class="time num">{duration(player.time)}</span>
      {#if player.error}
        <div class="err" title={player.error}>{player.error}</div>
      {:else}
        <div class="wavebox">
          <Waveform
            trackId={t.id}
            duration={player.duration}
            position={player.time}
            getPosition={currentTime}
            animate={player.playing}
            onseek={seek}
            height={40}
          />
        </div>
      {/if}
      <span class="time num faint">{duration(player.duration)}</span>
    </div>

    <div class="side">
      <button class="icon" title={player.muted ? 'Unmute' : 'Mute'} aria-label="Mute" onclick={toggleMute}>
        {#if volumeIcon === 'off'}<VolumeX size={18} />{:else if volumeIcon === 'low'}<Volume1 size={18} />{:else}<Volume2
            size={18}
          />{/if}
      </button>
      <input
        class="volume"
        type="range"
        min="0"
        max="1"
        step="0.01"
        value={player.muted ? 0 : player.volume}
        oninput={(e) => setVolume(Number((e.target as HTMLInputElement).value))}
        aria-label="Volume"
        style:--v="{(player.muted ? 0 : player.volume) * 100}%"
      />
      <button class="icon" title="Close the player" aria-label="Close player" onclick={stop}><X size={18} /></button>
    </div>
  {:else}
    <div class="idle">
      <Play size={14} />
      <span>Press <kbd>▶</kbd> on any track to listen. In the player: <kbd>Space</kbd> play / pause, <kbd>←</kbd>
        <kbd>→</kbd> jump 10 s.</span
      >
      <span class="more"><kbd>Ctrl</kbd> <kbd>K</kbd> commands · <kbd>?</kbd> all shortcuts</span>
    </div>
  {/if}
</footer>

<style>
  footer {
    grid-column: 1 / -1;
    position: relative;
    display: grid;
    grid-template-columns: minmax(260px, 1.1fr) auto minmax(300px, 2.2fr) auto;
    gap: 1.5rem;
    align-items: center;
    padding: 0 1rem;
    height: var(--player);
    background:
      radial-gradient(600px 120px at 0% 50%, color-mix(in srgb, var(--glow) 22%, transparent), transparent 70%),
      var(--surface);
    border-top: 1px solid var(--border);
    transition: background var(--slow) var(--ease);
  }
  footer.empty {
    display: flex;
    height: 38px;
  }
  .idle {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    color: var(--faint);
    font-size: 0.85rem;
  }
  .now {
    display: flex;
    align-items: center;
    gap: 0.75rem;
    min-width: 0;
  }
  .names {
    min-width: 0;
    flex: 1;
  }
  .title {
    font-weight: 600;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .mix {
    margin-left: 0.3em;
    font-weight: 450;
    color: var(--muted);
  }
  .artist {
    color: var(--muted);
    font-size: 0.85rem;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .chips {
    display: flex;
    gap: 0.35rem;
    align-items: center;
  }
  .bpm {
    font-size: 0.8rem;
    font-weight: 640;
    padding: 0 0.45rem;
    border-radius: 999px;
    background: var(--surface-3);
    line-height: 1.55;
    white-space: nowrap;
  }
  .bpm small {
    font-size: 0.65rem;
    color: var(--muted);
    font-weight: 560;
  }
  .transport {
    display: flex;
    align-items: center;
    gap: 0.25rem;
  }
  .playpause {
    width: 40px;
    height: 40px;
    padding: 0;
    border-radius: 50%;
    border: none;
    background: var(--text);
    color: var(--bg);
    box-shadow: var(--shadow-sm);
  }
  .playpause:hover:not(:disabled) {
    background: var(--accent);
    color: var(--accent-text);
    border: none;
    transform: scale(1.05);
  }
  .playpause :global(.spin) {
    animation: spin 0.9s linear infinite;
  }
  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }
  .timeline {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    min-width: 0;
  }
  .wavebox {
    flex: 1;
    min-width: 0;
  }
  .time {
    font-size: 0.78rem;
    width: 3.2em;
    text-align: center;
    flex: none;
  }
  .err {
    flex: 1;
    color: var(--bad);
    font-size: 0.85rem;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .side {
    display: flex;
    align-items: center;
    gap: 0.25rem;
  }
  .volume {
    width: 92px;
    padding: 0;
    border: none;
    background: none;
    appearance: none;
    height: 18px;
  }
  .volume::-webkit-slider-runnable-track {
    height: 4px;
    border-radius: 2px;
    background: linear-gradient(90deg, var(--text) var(--v), var(--surface-4) var(--v));
  }
  .volume::-webkit-slider-thumb {
    appearance: none;
    width: 12px;
    height: 12px;
    margin-top: -4px;
    border-radius: 50%;
    background: var(--text);
    box-shadow: var(--shadow-sm);
  }
  .volume::-moz-range-track {
    height: 4px;
    border-radius: 2px;
    background: linear-gradient(90deg, var(--text) var(--v), var(--surface-4) var(--v));
  }
  .volume::-moz-range-thumb {
    width: 12px;
    height: 12px;
    border: none;
    border-radius: 50%;
    background: var(--text);
  }
  .volume:focus {
    outline: none;
  }
  .volume:focus-visible::-webkit-slider-thumb {
    outline: 2px solid var(--accent);
  }
  .more {
    margin-left: auto;
  }
</style>
