<script lang="ts">
  import { CircleAlert, CircleCheck, Info, X } from '@lucide/svelte'
  import { fly } from 'svelte/transition'
  import { dismiss, hold, release, toasts } from '../lib/toast.svelte'
</script>

<div class="toaster" aria-live="polite">
  {#each toasts as t (t.id)}
    <div
      class={['toast', t.tone]}
      role={t.tone === 'error' ? 'alert' : 'status'}
      transition:fly={{ y: 12, duration: 180 }}
      onmouseenter={() => hold(t.id)}
      onmouseleave={() => release(t.id)}
    >
      <span class="icon">
        {#if t.tone === 'error'}<CircleAlert size={18} />{:else if t.tone === 'info'}<Info size={18} />{:else}<CircleCheck
            size={18}
          />{/if}
      </span>
      <span class="text">{t.text}</span>
      {#if t.action}
        <button
          class="small"
          onclick={() => {
            t.action?.run()
            dismiss(t.id)
          }}>{t.action.label}{#if t.action.key}{' '}<kbd>{t.action.key}</kbd>{/if}</button
        >
      {/if}
      <button class="icon close" aria-label="Close" onclick={() => dismiss(t.id)}><X size={15} /></button>
    </div>
  {/each}
</div>

<style>
  .toaster {
    position: fixed;
    right: 1.25rem;
    bottom: 1.25rem;
    z-index: 50;
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    gap: var(--s-3);
    pointer-events: none;
  }
  :global(.shell:has(> footer)) ~ .toaster {
    bottom: calc(var(--player) + 1rem);
  }
  .toast {
    pointer-events: auto;
    display: flex;
    align-items: center;
    gap: var(--s-4);
    max-width: 460px;
    padding: var(--s-4) var(--s-4) var(--s-4) var(--s-5);
    border-radius: var(--radius-lg);
    background: var(--surface-3);
    border: 1px solid var(--border-strong);
    box-shadow: var(--shadow);
  }
  .icon {
    display: flex;
  }
  .ok .icon {
    color: var(--ok);
  }
  .error .icon {
    color: var(--bad);
  }
  .info .icon {
    color: var(--info);
  }
  .text {
    flex: 1;
    min-width: 0;
  }
  .close {
    width: var(--control);
    height: var(--control);
  }
</style>
