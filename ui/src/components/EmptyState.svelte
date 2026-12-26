<script lang="ts">
  // A friendly "nothing here yet" with one clear next step.
  import type { Component, Snippet } from 'svelte'

  let {
    icon: Icon,
    title,
    text,
    children,
  }: { icon?: Component<{ size?: number; strokeWidth?: number }>; title: string; text?: string; children?: Snippet } =
    $props()
</script>

<div class="empty">
  {#if Icon}
    <div class="halo"><Icon size={30} strokeWidth={1.6} /></div>
  {/if}
  <h2>{title}</h2>
  {#if text}<p>{text}</p>{/if}
  {#if children}<div class="actions">{@render children()}</div>{/if}
</div>

<style>
  .empty {
    display: flex;
    flex-direction: column;
    align-items: center;
    text-align: center;
    padding: var(--s-9) var(--s-5);
    animation: cw-fade-in var(--slow) var(--ease);
  }
  .halo {
    color: var(--faint);
    margin-bottom: var(--s-4);
  }
  h2 {
    margin: 0 0 var(--s-2);
  }
  p {
    margin: 0;
    color: var(--muted);
    max-width: 440px;
  }
  .actions {
    margin-top: var(--s-6);
    display: flex;
    gap: var(--s-3);
  }
</style>
