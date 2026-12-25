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
    padding: 3rem 1rem;
    animation: cw-fade-in var(--slow) var(--ease);
  }
  .halo {
    display: grid;
    place-items: center;
    width: 68px;
    height: 68px;
    border-radius: 50%;
    color: var(--accent);
    background: radial-gradient(circle, var(--accent-soft), transparent 70%);
    box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--accent) 20%, transparent);
    margin-bottom: 0.9rem;
  }
  h2 {
    margin: 0 0 0.35rem;
  }
  p {
    margin: 0;
    color: var(--muted);
    max-width: 440px;
  }
  .actions {
    margin-top: 1.1rem;
    display: flex;
    gap: 0.5rem;
  }
</style>
