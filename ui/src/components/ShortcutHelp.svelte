<script lang="ts">
  // "?" shows every keyboard shortcut.
  import { X } from '@lucide/svelte'
  import { tick } from 'svelte'
  import { ui } from '../lib/ui.svelte'

  const GROUPS: { title: string; keys: [string[], string][] }[] = [
    {
      title: 'Everywhere',
      keys: [
        [['Ctrl', 'K'], 'Command palette: pages, songs, actions'],
        [['?'], 'This list'],
        [['Space'], 'Play / pause'],
        [['←', '→'], 'Jump 10 s back / forward'],
        [['Shift', '← →'], 'Jump 30 s'],
        [['Esc'], 'Close a dialog, or back to the list'],
        [['Drag'], 'The line between two parts of a page: wider or narrower. Double-click: back to normal'],
      ],
    },
    {
      title: 'Library',
      keys: [
        [['/'], 'Search'],
        [['V'], 'Switch view: list, split, explore'],
        [['↑', '↓'], 'Move through the list'],
        [['PgUp', 'PgDn'], 'A page up / down'],
        [['Shift', '↑ ↓'], 'Select several'],
        [['Ctrl', 'Space'], 'Add the song to the selection, or take it out'],
        [['Enter'], 'Go to the song panel'],
        [['I'], 'Show or hide the song panel'],
        [['Shift', 'F10'], 'Everything else for the selected songs'],
        [['Space'], 'Play the song'],
        [['E'], 'Edit details of the selected songs'],
        [['G'], 'Set a genre for the selected songs'],
        [['T'], 'Your tags on the selected songs'],
        [['P'], 'Add the selected songs to a playlist'],
        [['C'], 'Set cues in the selected songs'],
        [['Ctrl', 'A'], 'Select every song in the list'],
        [['Drag'], 'A column name: put the column elsewhere'],
      ],
    },
    {
      title: 'Your ear: answer',
      keys: [
        [['Y'], 'Yes'],
        [['N'], 'No'],
        [['S'], 'Later'],
        [['Z'], 'Undo the last answer'],
        [['Space'], 'Listen'],
        [['←', '→'], 'Another song of the group'],
        [['T'], 'Take some songs out of the group'],
        [['O'], 'One by one, or all at once'],
        [['1', '–', '9'], 'Pick a recording, or untick a detail'],
      ],
    },
    {
      title: 'Set cues',
      keys: [
        [['F'], 'Songs with a moment like this one'],
        [['1', '–', '8'], 'Hot cue A to H: set it, or play from it'],
        [['Shift', '1 – 8'], 'Remove the hot cue'],
        [['M'], 'Set a memory point'],
        [['L'], 'Set a loop, or remove it'],
        [['←', '→'], 'Move the chosen cue (or the song) by a beat'],
        [['Shift', '← →'], 'By a thousandth of a second'],
        [['S'], 'On the beat, on or off'],
        [['Del'], 'Remove the chosen cue'],
        [['Z'], 'Undo'],
        [['N', 'B'], 'Next / previous song'],
        [['+', '-'], 'Zoom'],
      ],
    },
    {
      title: 'Duplicates',
      keys: [
        [['J', 'K'], 'Next / previous group'],
        [['1', '–', '9'], 'Keep copy 1 … 9'],
        [['Enter'], 'Resolve (asks first)'],
        [['N'], 'Not duplicates'],
        [['H'], 'Hear the difference between the copies'],
        [['Space'], 'Play the copy you keep'],
      ],
    },
    {
      title: 'Charts and waveforms',
      keys: [
        [['←', '→'], 'Move along a chart or waveform'],
        [['Shift', '← →'], 'Select a range in a chart'],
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
    background: var(--scrim);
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
    padding: var(--s-5) var(--s-6) var(--s-6);
  }
  header {
    display: flex;
    justify-content: space-between;
    align-items: center;
  }
  h2 {
    margin: 0;
    font-size: var(--t-4);
  }
  .cols {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: var(--s-4) var(--s-8);
    margin-top: var(--s-4);
  }
  h3 {
    font-size: var(--t-2);
    color: var(--faint);
    margin: var(--s-5) 0 var(--s-3);
  }
  dl {
    display: grid;
    grid-template-columns: auto 1fr;
    gap: var(--s-3) var(--s-5);
    margin: 0;
    align-items: center;
  }
  dt {
    display: flex;
    gap: var(--s-1);
    justify-content: flex-end;
    align-items: center;
    white-space: nowrap;
  }
  dd {
    margin: 0;
    color: var(--muted);
    font-size: var(--t-2);
  }
  @keyframes fade {
    from {
      opacity: 0;
    }
  }
</style>
