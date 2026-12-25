<script lang="ts">
  import {
    Activity,
    Copy,
    History,
    ListChecks,
    LayoutDashboard,
    Library,
    Network,
    ListMusic,
    Moon,
    PanelLeftClose,
    PanelLeftOpen,
    Search,
    Settings,
    Sun,
    TriangleAlert,
  } from '@lucide/svelte'
  import type { Component } from 'svelte'
  import { onMount } from 'svelte'
  import { counts, refreshCounts } from '../lib/counts.svelte'
  import { activeJob, eta, jobState, JOB_LABELS, whenJobFinishes } from '../lib/jobs.svelte'
  import { route } from '../lib/router.svelte'
  import { toggleSidebar, toggleTheme, ui } from '../lib/ui.svelte'

  const collapsed = $derived(ui.collapsed)
  const light = $derived(ui.light)
  const mac = /Mac|iPhone|iPad/.test(navigator.platform)

  type Item = {
    page: string
    label: string
    icon: Component<{ size?: number; strokeWidth?: number }>
    count?: () => number | null
    tone?: 'warn' | 'info'
  }
  const sections: { title?: string; items: Item[] }[] = [
    {
      items: [
        { page: 'library', label: 'Library', icon: Library, count: () => counts.tracks },
        { page: 'overview', label: 'Overview', icon: LayoutDashboard },
        { page: 'playlists', label: 'Playlists', icon: ListMusic, count: () => counts.toCheck || null, tone: 'info' },
        { page: 'genres', label: 'Genres', icon: Network },
      ],
    },
    {
      title: 'Cleanup',
      items: [
        { page: 'duplicates', label: 'Duplicates', icon: Copy, count: () => counts.duplicates || null, tone: 'warn' },
        { page: 'issues', label: 'Issues', icon: TriangleAlert, count: () => counts.issues || null, tone: 'warn' },
        { page: 'review', label: 'Review', icon: ListChecks, count: () => counts.review || null, tone: 'info' },
        { page: 'history', label: 'History', icon: History },
      ],
    },
    {
      title: 'App',
      items: [
        { page: 'jobs', label: 'Jobs', icon: Activity },
        { page: 'settings', label: 'Settings', icon: Settings },
      ],
    },
  ]


  const job = $derived(activeJob())
  const pct = $derived(job && job.total ? Math.min(100, (100 * job.done) / job.total) : 0)

  function compact(n: number): string {
    return n >= 10000 ? `${Math.round(n / 1000)}k` : n.toLocaleString()
  }

  $effect(() => {
    void route.page
    refreshCounts()
  })
  onMount(() => whenJobFinishes(() => void refreshCounts()))
</script>

<nav class={{ collapsed }}>
  <a class="brand" href="#/library" title="Cratewise">
    <svg viewBox="0 0 32 32" width="26" height="26" aria-hidden="true">
      <defs>
        <linearGradient id="cw-g" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stop-color="var(--accent-hover)" />
          <stop offset="1" stop-color="var(--accent)" />
        </linearGradient>
      </defs>
      <rect x="2" y="2" width="28" height="28" rx="8" fill="url(#cw-g)" />
      <g fill="var(--accent-text)">
        <rect x="8" y="13" width="2.6" height="6" rx="1.3" />
        <rect x="12.4" y="9" width="2.6" height="14" rx="1.3" />
        <rect x="16.8" y="11.5" width="2.6" height="9" rx="1.3" />
        <rect x="21.2" y="14" width="2.6" height="4" rx="1.3" />
      </g>
    </svg>
    {#if !collapsed}<span>Cratewise</span>{/if}
  </a>

  <button class="find" onclick={() => (ui.palette = true)} title="Go to, find, run ({mac ? '⌘' : 'Ctrl'}+K)" aria-label={collapsed ? 'Search' : undefined}>
    <Search size={16} />
    {#if !collapsed}<span class="find-label">Search…</span><kbd>{mac ? '⌘' : 'Ctrl'} K</kbd>{/if}
  </button>

  {#each sections as s (s.title ?? '')}
    {#if s.title}
      {#if collapsed}<div class="sep"></div>{:else}<div class="group">{s.title}</div>{/if}
    {/if}
    {#each s.items as item (item.page)}
      {@render link(item, item.count?.() ?? null)}
    {/each}
  {/each}

  <div class="spacer"></div>

  {#if job}
    <a class="job" href="#/jobs" title="{JOB_LABELS[job.kind] ?? job.kind}: {job.message ?? ''}">
      {#if collapsed}
        <svg viewBox="0 0 36 36" width="28" height="28" class="ring" aria-hidden="true">
          <circle cx="18" cy="18" r="15" />
          <circle cx="18" cy="18" r="15" class="fill" style:stroke-dasharray="{(pct / 100) * 94.2} 94.2" />
        </svg>
      {:else}
        <div class="jobhead">
          <span class="pulse"></span>
          <span class="jobname">{JOB_LABELS[job.kind] ?? job.kind}{job.status === 'paused' ? ' (paused)' : ''}</span>
          {#if job.total}<span class="num faint">{Math.floor(pct)}%</span>{/if}
        </div>
        {#if job.total}<div class="progress"><div style="width: {pct}%"></div></div>{/if}
        <div class="jobmsg faint">{eta(job) || job.message || 'Working…'}</div>
      {/if}
    </a>
  {:else if !jobState.connected}
    {#if !collapsed}<div class="jobmsg faint offline">Connecting…</div>{/if}
  {/if}

  <div class="footer">
    <button class="icon" onclick={toggleTheme} title={light ? 'Dark theme' : 'Light theme'} aria-label="Switch theme">
      {#if light}<Moon size={17} />{:else}<Sun size={17} />{/if}
    </button>
    <button
      class="icon"
      onclick={toggleSidebar}
      title={collapsed ? 'Show labels' : 'Icons only'}
      aria-label="Collapse sidebar"
    >
      {#if collapsed}<PanelLeftOpen size={17} />{:else}<PanelLeftClose size={17} />{/if}
    </button>
  </div>
</nav>

{#snippet link(item: Item, n: number | null)}
  <a
    class={{ item: true, active: route.page === item.page }}
    href="#/{item.page}"
    title={collapsed ? `${item.label}${n ? ` (${n.toLocaleString()})` : ''}` : undefined}
  >
    <item.icon size={18} strokeWidth={1.8} />
    {#if !collapsed}<span class="label">{item.label}</span>{/if}
    {#if n}
      <span class={['count', item.tone, { dot: collapsed }]}>{collapsed ? '' : compact(n)}</span>
    {/if}
  </a>
{/snippet}

<style>
  nav {
    grid-row: 1;
    display: flex;
    flex-direction: column;
    background: var(--surface);
    border-right: 1px solid var(--border);
    padding: 0.85rem 0.6rem 0.6rem;
    gap: 2px;
    min-width: 0;
    overflow: hidden;
  }
  .brand {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    font-weight: 700;
    font-size: 1.1rem;
    letter-spacing: -0.02em;
    color: var(--text);
    padding: 0.15rem 0.45rem 1.1rem;
  }
  .brand:hover {
    text-decoration: none;
  }
  .item {
    position: relative;
    display: flex;
    align-items: center;
    gap: 0.7rem;
    color: var(--muted);
    padding: 0.45rem 0.6rem;
    border-radius: var(--radius);
    font-weight: 520;
    transition:
      background var(--fast) var(--ease),
      color var(--fast) var(--ease);
  }
  .item:hover {
    background: var(--surface-2);
    color: var(--text);
    text-decoration: none;
  }
  .item.active {
    background: var(--accent-soft);
    color: var(--text);
  }
  .item.active :global(svg) {
    color: var(--accent);
  }
  .item.active::before {
    content: '';
    position: absolute;
    left: -0.6rem;
    top: 8px;
    bottom: 8px;
    width: 3px;
    border-radius: 0 3px 3px 0;
    background: var(--accent);
  }
  .label {
    flex: 1;
    white-space: nowrap;
  }
  .count {
    font-size: 0.72rem;
    font-weight: 620;
    font-variant-numeric: tabular-nums;
    padding: 0 0.42rem;
    border-radius: 999px;
    line-height: 1.6;
    color: var(--muted);
    background: var(--surface-3);
  }
  .count.warn {
    color: var(--warn);
    background: color-mix(in srgb, var(--warn) 14%, transparent);
  }
  .count.info {
    color: var(--info);
    background: color-mix(in srgb, var(--info) 14%, transparent);
  }
  .count.dot {
    position: absolute;
    top: 6px;
    right: 7px;
    width: 7px;
    height: 7px;
    padding: 0;
    background: currentColor;
  }
  .group {
    color: var(--faint);
    font-size: 0.7rem;
    font-weight: 620;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    padding: 1rem 0.6rem 0.35rem;
  }
  .sep {
    height: 1px;
    background: var(--border);
    margin: 0.6rem 0.4rem;
  }
  .spacer {
    flex: 1;
  }
  .job {
    display: block;
    color: var(--text);
    padding: 0.6rem 0.65rem;
    margin-bottom: 0.4rem;
    border-radius: var(--radius-lg);
    background: var(--surface-2);
    border: 1px solid var(--border);
    font-size: 0.82rem;
  }
  .job:hover {
    text-decoration: none;
    border-color: var(--border-strong);
  }
  .jobhead {
    display: flex;
    align-items: center;
    gap: 0.45rem;
    margin-bottom: 0.4rem;
  }
  .jobname {
    flex: 1;
    font-weight: 600;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .jobmsg {
    margin-top: 0.35rem;
    font-size: 0.75rem;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .offline {
    padding: 0 0.6rem 0.5rem;
  }
  .pulse {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: var(--accent);
    animation: pulse 1.4s ease-in-out infinite;
  }
  @keyframes pulse {
    50% {
      opacity: 0.3;
    }
  }
  .ring circle {
    fill: none;
    stroke: var(--surface-4);
    stroke-width: 3.5;
  }
  .ring .fill {
    stroke: var(--accent);
    transform: rotate(-90deg);
    transform-origin: center;
    stroke-linecap: round;
  }
  .footer {
    display: flex;
    gap: 0.25rem;
    padding: 0.3rem 0.15rem 0;
    border-top: 1px solid var(--border);
  }
  nav.collapsed {
    align-items: center;
    padding-left: 0.4rem;
    padding-right: 0.4rem;
  }
  nav.collapsed .brand {
    padding: 0.15rem 0 1.1rem;
  }
  nav.collapsed .item {
    padding: 0.55rem;
  }
  nav.collapsed .item.active::before {
    left: -0.4rem;
  }
  nav.collapsed .job {
    padding: 0.3rem;
    background: none;
    border: none;
  }
  nav.collapsed .footer {
    flex-direction: column;
  }
  .find {
    display: flex;
    align-items: center;
    gap: 0.55rem;
    width: 100%;
    margin: 0 0 0.8rem;
    padding: 0.4rem 0.6rem;
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    color: var(--faint);
    font-size: 0.88rem;
    justify-content: flex-start;
  }
  .find:hover {
    color: var(--muted);
    border-color: var(--border-strong);
  }
  .collapsed .find {
    justify-content: center;
    padding: 0.45rem 0;
  }
  .find-label {
    flex: 1;
    text-align: left;
  }
  .find kbd {
    font-size: 0.68rem;
  }
</style>
