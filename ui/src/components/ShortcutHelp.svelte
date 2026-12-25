<script lang="ts">
  // "?" shows every keyboard shortcut (U7).
  import { X } from '@lucide/svelte'
  import { tick } from 'svelte'
  import { ui } from '../lib/ui.svelte'

  const GROUPS: { title: string; keys: [string[], string][] }[] = [
    {
      title: 'Everywhere',
      keys: [
        [['Ctrl', 'K'], 'Command palette: pages, tracks, actions'],
        [['?'], 'This list'],
        [['Space'], 'Play / pause'],
        [['←', '→'], 'Jump 10 s back / forward'],
        [['Shift', '← →'], 'Jump 30 s'],
        [['Esc'], 'Close a dialog or the track detail'],
      ],
    },
    {
      title: 'Library',
      keys: [
        [['/'], 'Search'],
        [['↑', '↓'], 'Move through the list'],
        [['PgUp', 'PgDn'], 'A page up / down'],
        [['Enter'], 'Open the track detail'],
        [['Space'], 'Play the selected track'],
        [['E'], 'Edit details of the selected tracks'],
        [['G'], 'Set a genre for the selected tracks'],
      ],
    },
    {
      title: 'Duplicates',
      keys: [
        [['J', 'K'], 'Next / previous group'],
        [['1', '–', '9'], 'Keep copy 1 … 9'],
        [['Enter'], 'Resolve (asks first)'],
        [['N'], 'Not duplicates'],
        [['Space'], 'Play the copy you keep'],
      ],
    },
    {
      title: 'Charts and waveforms',
      keys: [
        [['←', '→'], 'Move along (BPM, set flow, waveform)'],
        [['Enter'], 'Open / play what is selected'],
      ],
    },
  ]

  let closeBtn: HTMLButtonElement | undefined = $state()
  let returnFocus: HTMLElement | null = null
  $effect(() => {
    if (ui.shortcuts) {
      returnFocus = document.activeElement as HTMLElement | null
      tick().then(() => closeBtn?.focus())
    }
  })
  function close() {
    ui.shortcuts = false
    returnFocus?.focus?.()
  }
  function keydown(e: KeyboardEvent) {
    if (!ui.shortcuts || e.defaultPrevented) return // the "?" that just opened it
    if (e.key === 'Escape' || e.key === '?') {
      e.preventDefault()
      e.stopPropagation()
      close()
    } else if (e.key === 'Tab') e.preventDefault()
  }
</script>

<svelte:window onkeydown={keydown} />

{#if ui.shortcuts}
  <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
  <div class="backdrop" onclick={(e) => e.target === e.currentTarget && close()}>
    <div class="sheet" role="dialog" aria-modal="true" aria-labelledby="keys-title">
      <header>
        <h2 id="keys-title">Keyboard shortcuts</h2>
        <button class="icon" bind:this={closeBtn} onclick={close} aria-label="Close"><X size={17} /></button>
      </header>
      <div class="cols">
        {#each GROUPS as g (g.title)}
          <section>
            <h3>{g.title}</h3>
            <dl>
              {#each g.keys as [keys, what] (what)}
                <dt>{#each keys as k, i (i)}{#if k === '–'}<span class="faint">–</span>{:else}<kbd>{k}</kbd>{/if}{/each}</dt>
                <dd>{what}</dd>
              {/each}
            </dl>
          </section>
        {/each}
      </div>
    </div>
  </div>
{/if}

<style>
  .backdrop {
    position: fixed;
    inset: 0;
    z-index: 60;
    background: rgb(0 0 0 / 0.45);
    display: grid;
    place-items: center;
    animation: fade var(--fast) var(--ease);
  }
  .sheet {
    width: min(820px, 94vw);
    max-height: 86vh;
    overflow-y: auto;
    background: var(--surface-2);
    border: 1px solid var(--border-strong);
    border-radius: var(--radius-lg);
    box-shadow: var(--shadow);
    padding: 1rem 1.3rem 1.3rem;
  }
  header {
    display: flex;
    justify-content: space-between;
    align-items: center;
  }
  h2 {
    margin: 0;
    font-size: 1.15rem;
  }
  .cols {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 0.6rem 2.2rem;
    margin-top: 0.6rem;
  }
  h3 {
    font-size: 0.75rem;
    text-transform: uppercase;
    letter-spacing: 0.07em;
    color: var(--faint);
    margin: 0.8rem 0 0.4rem;
  }
  dl {
    display: grid;
    grid-template-columns: auto 1fr;
    gap: 0.4rem 0.9rem;
    margin: 0;
    align-items: center;
  }
  dt {
    display: flex;
    gap: 0.2rem;
    justify-content: flex-end;
    align-items: center;
    white-space: nowrap;
  }
  dd {
    margin: 0;
    color: var(--muted);
    font-size: 0.9rem;
  }
  @keyframes fade {
    from {
      opacity: 0;
    }
  }
</style>
