<script lang="ts">
  // Title row of a page: title, a short line about what's on it, actions on the right.
  import type { Snippet } from 'svelte'

  let {
    title,
    subtitle,
    children,
  }: { title: string; subtitle?: string | null; children?: Snippet } = $props()
</script>

<header>
  <div class="titles">
    <h1>{title}</h1>
    {#if subtitle}<p class="sub">{subtitle}</p>{/if}
  </div>
  {#if children}<div class="actions">{@render children()}</div>{/if}
</header>

<style>
  header {
    display: flex;
    align-items: flex-end;
    gap: 1rem;
    margin-bottom: 1.25rem;
    animation: cw-fade-in var(--slow) var(--ease);
  }
  .titles {
    flex: 1;
    min-width: 0;
  }
  h1 {
    margin: 0;
  }
  .sub {
    margin: 0.3rem 0 0;
    color: var(--muted);
  }
  .actions {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    flex-wrap: wrap;
    justify-content: flex-end;
  }
</style>
