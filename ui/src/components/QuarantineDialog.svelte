<script lang="ts">
  // The one confirm dialog for moving files to quarantine (see lib/quarantine.svelte.ts).
  import { bytes, count } from '../lib/format'
  import { protection } from '../lib/protection.svelte'
  import ProtectedNote from './ProtectedNote.svelte'
  import { closeDialog, confirmPlan, finishIfDone, moveJob, quarantine } from '../lib/quarantine.svelte'

  let showFiles = $state(false)
  let confirmBtn: HTMLButtonElement | undefined = $state()

  const plan = $derived(quarantine.plan)
  const job = $derived(moveJob())
  const pct = $derived(job && job.total ? (100 * job.done) / job.total : 0)

  $effect(() => {
    void job?.status
    finishIfDone()
  })

  // Enter confirms right away (fast duplicate review: Enter, Enter).
  $effect(() => {
    if (quarantine.stage === 'confirm') confirmBtn?.focus()
  })

  function keydown(e: KeyboardEvent) {
    if (quarantine.stage === 'closed') return
    if (e.key === 'Escape') {
      e.preventDefault()
      closeDialog()
    }
  }

  const result = $derived(job?.result as { done?: number; failed?: number; bytes?: number } | null | undefined)
</script>

<svelte:window onkeydown={keydown} />

{#if quarantine.stage !== 'closed'}
  <div class="backdrop">
    <div class="dialog card" role="dialog" aria-modal="true" aria-labelledby="qd-title">
      {#if quarantine.stage === 'planning'}
        <p class="muted">Checking the files…</p>
      {:else if quarantine.stage === 'error'}
        <h2 id="qd-title">Can't do that</h2>
        <p class="error">{quarantine.error}</p>
        <div class="buttons"><button onclick={closeDialog}>Close</button></div>
      {:else if plan && quarantine.stage === 'confirm'}
        <h2 id="qd-title">Move {plan.count === 1 ? 'this file' : `${count(plan.count)} files`} to quarantine?</h2>
        <p class="muted small">{plan.label}</p>
        {#if plan.count}
          <p>
            <strong>{count(plan.count)} file{plan.count === 1 ? '' : 's'}</strong> ({bytes(plan.total_bytes)}) will be
            moved to the quarantine folder. Nothing is deleted, and you can undo this in History.
          </p>
          <p class="muted small">Into: <span class="mono">{plan.folder}</span></p>
        {:else}
          <p>Nothing can be moved.</p>
        {/if}
        {#each plan.warnings as w (w)}<p class="tone-warn small">{w}</p>{/each}
        {#if plan.skipped.length}
          <ul class="small skipped">
            {#each plan.skipped.slice(0, 20) as s (s.track_id)}
              <li><span class="mono">{s.path ?? `track ${s.track_id}`}</span>: {s.reason}</li>
            {/each}
            {#if plan.skipped.length > 20}<li class="muted">… and {plan.skipped.length - 20} more</li>{/if}
          </ul>
        {/if}
        {#if plan.count}
          <button class="link small" onclick={() => (showFiles = !showFiles)}
            >{showFiles ? 'Hide' : 'Show'} the files {showFiles ? '▴' : '▾'}</button
          >
          {#if showFiles}
            <div class="files">
              {#each plan.moves as m (m.track_id)}
                <div class="mono small" title={m.dst}>{m.src}{m.note ? ` (${m.note})` : ''}</div>
              {/each}
            </div>
          {/if}
        {/if}
        <ProtectedNote onleave={closeDialog} />
        <div class="buttons">
          <button onclick={closeDialog}>{protection.on ? 'Close' : 'Cancel'}</button>
          {#if plan.count && !protection.on}
            <button class="primary" bind:this={confirmBtn} onclick={confirmPlan}
              >Move {count(plan.count)} file{plan.count === 1 ? '' : 's'}</button
            >
          {/if}
        </div>
      {:else if quarantine.stage === 'moving'}
        <h2 id="qd-title">Moving files…</h2>
        <div class="progress"><div style="width: {pct}%"></div></div>
        <p class="muted small">
          {#if job?.total}{count(job.done)} / {count(job.total)}{:else}{job?.message ?? 'Starting…'}{/if}
        </p>
      {:else if quarantine.stage === 'done'}
        <h2 id="qd-title">Done</h2>
        {#if job?.status === 'completed'}
          <p>
            Moved {count(result?.done ?? 0)} file{result?.done === 1 ? '' : 's'} ({bytes(result?.bytes ?? 0)}) to
            quarantine.
          </p>
          {#if result?.failed}
            <p class="tone-warn">
              {count(result.failed)} file{result.failed === 1 ? '' : 's'} couldn't be moved and stayed where they were.
              See <a href="#/history" onclick={closeDialog}>History</a> for the reasons.
            </p>
          {/if}
        {:else}
          <p class="tone-warn">{job?.message ?? job?.status}</p>
        {/if}
        <div class="buttons">
          <a class="button" href="#/history" onclick={closeDialog}>Open History (undo)</a>
          <button class="primary" bind:this={confirmBtn} onclick={closeDialog}>OK</button>
        </div>
      {/if}
    </div>
  </div>
{/if}

<style>
  .backdrop {
    position: fixed;
    inset: 0;
    background: var(--scrim);
    display: grid;
    place-items: center;
    z-index: 50;
  }
  .dialog {
    width: min(640px, 92vw);
    max-height: 85vh;
    overflow: auto;
  }
  h2 {
    margin-top: 0;
  }
  .skipped {
    max-height: 140px;
    overflow: auto;
    padding-left: var(--s-6);
  }
  .files {
    max-height: 200px;
    overflow: auto;
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: var(--s-3) var(--s-4);
    margin-top: var(--s-3);
  }
  .files div {
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .buttons {
    display: flex;
    justify-content: flex-end;
    gap: var(--s-3);
    margin-top: var(--s-5);
  }
</style>
