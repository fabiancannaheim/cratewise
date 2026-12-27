<script lang="ts">
  // The way around, different in each direction: words on top (A), a rail (B), a list (C).
  import { AudioLines, Library, ListChecks, ListMusic, Usb, Sparkles, Settings, LayoutDashboard, Ellipsis } from '@lucide/svelte'
  import type { Snippet } from 'svelte'
  import { counts, opts } from './state.svelte'
  let { children }: { children: Snippet } = $props()
  const n = $derived(Object.values(counts()).reduce((a, b) => a + b, 0))
  const NAV = [
    { id: 'library', label: 'Library', icon: Library },
    { id: 'playlists', label: 'Playlists', icon: ListMusic },
    { id: 'usb', label: 'USB stick', icon: Usb },
    { id: 'review', label: 'Review', icon: ListChecks },
    { id: 'clean', label: 'Clean up', icon: Sparkles },
    { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  ]
</script>

<div class="frame {opts.proto}">
  <nav aria-label="Main">
    <span class="logo"><AudioLines size={20} /></span>
    {#each NAV as x (x.id)}
      {@const live = x.id === 'library' || x.id === 'review'}
      <a href={live ? `#${opts.proto}/${x.id}` : undefined} class={{ on: opts.page === x.id, off: !live }} aria-current={opts.page === x.id ? 'page' : undefined} title={live ? undefined : 'Not in this prototype'}>
        {#if opts.proto !== 'a'}<x.icon size={20} />{/if}<span>{x.label}</span>{#if x.id === 'review' && n}<b class="num">{n.toLocaleString('en')}</b>{/if}
      </a>
    {/each}
    <span class="grow"></span>
    <a class="off" title="Not in this prototype">{#if opts.proto === 'a'}<Ellipsis size={20} />{:else}<Settings size={20} />{/if}<span>{opts.proto === 'a' ? 'More' : 'Settings'}</span></a>
  </nav>
  <main>{@render children()}</main>
</div>

<style>
  .frame { height: 100%; display: flex; }
  .a { flex-direction: column; }
  main { flex: 1; min-width: 0; min-height: 0; }
  nav { display: flex; background: var(--surface); }
  .logo { display: grid; place-items: center; width: 34px; height: 34px; border-radius: 8px; background: var(--text); color: var(--bg); }
  a { position: relative; display: flex; align-items: center; gap: 10px; color: var(--muted); text-decoration: none; font-size: var(--f-3); border-radius: 8px; }
  a:hover:not(.off) { color: var(--text); }
  .on { color: var(--text); font-weight: 600; }
  b { font-size: var(--f-1); font-weight: 600; padding: 0 7px; border-radius: 99px; background: var(--surface-4); color: var(--text); }
  .a nav { align-items: center; gap: 28px; padding: 0 28px; height: 60px; background: none; }
  .a .on::after { content: ''; position: absolute; left: 0; right: 0; bottom: -10px; height: 2px; background: var(--accent); }
  .b nav { flex-direction: column; align-items: center; gap: 6px; width: 92px; padding: 14px 6px; }
  .b nav a { flex-direction: column; gap: 4px; width: 100%; padding: 9px 0; font-size: var(--f-1); }
  .b .logo, .c .logo { margin-bottom: 12px; }
  .b b { position: absolute; top: 2px; left: 52%; font-size: 12px; padding: 0 5px; }
  .b .on, .c .on { background: var(--surface-3); }
  .c nav { flex-direction: column; gap: 2px; width: 196px; padding: 16px 12px; }
  .c nav a { padding: 0 12px; min-height: 40px; }
  .c b { margin-left: auto; }
</style>
