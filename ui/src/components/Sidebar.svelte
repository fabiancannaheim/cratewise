<script lang="ts">
  // The rail: every page with its name, what waits there, and the running job.
  import {
    Activity, Command, Copy, Download, History, Library, LayoutDashboard, ListChecks, ListMusic, Moon, Network, Settings, Sun,
    TriangleAlert, FolderTree, Usb,
  } from '@lucide/svelte'
  import type { Component } from 'svelte'
  import { onMount } from 'svelte'
  import { counts, refreshCounts } from '../lib/counts.svelte'
  import { activeJob, eta, jobState, JOB_LABELS, whenJobFinishes } from '../lib/jobs.svelte'
  import { route } from '../lib/router.svelte'
  import { updates } from '../lib/updates.svelte'
  import { toggleTheme, ui } from '../lib/ui.svelte'

  const mac = /Mac|iPhone|iPad/.test(navigator.platform)
  type Item = {
    page: string
    label: string
    icon: Component<{ size?: number; strokeWidth?: number }>
    count?: () => number
    what?: string
  }
  const MUSIC: Item[] = [
    { page: 'library', label: 'Library', icon: Library },
    { page: 'overview', label: 'Overview', icon: LayoutDashboard },
    { page: 'playlists', label: 'Playlists', icon: ListMusic, count: () => counts.toCheck, what: 'songs to check' },
    { page: 'usb', label: 'USB', icon: Usb },
    { page: 'genres', label: 'Genres', icon: Network },
  ]
  const CLEANUP: Item[] = [
    { page: 'duplicates', label: 'Duplicates', icon: Copy, count: () => counts.duplicates, what: 'songs owned more than once' },
    { page: 'issues', label: 'Issues', icon: TriangleAlert, count: () => counts.issues, what: 'open issues' },
    { page: 'review', label: 'Review', icon: ListChecks, count: () => counts.review, what: 'suggestions to review' },
    { page: 'tidy', label: 'Folders', icon: FolderTree },
    { page: 'history', label: 'History', icon: History },
  ]

  const job = $derived(activeJob())
  const pct = $derived(job && job.total ? Math.min(100, (100 * job.done) / job.total) : 0)
  const jobText = $derived(
    job
      ? [JOB_LABELS[job.kind] ?? job.kind, job.status === 'paused' ? 'paused' : '', job.total ? `${Math.floor(pct)} %` : '', eta(job) || job.message]
          .filter(Boolean)
          .join(' · ')
      : jobState.connected
        ? 'Scans and analysis'
        : 'Connecting…',
  )
  const compact = (n: number) => (n >= 1000 ? `${Math.round(n / 1000)}k` : String(n))

  $effect(() => {
    void route.page
    refreshCounts()
  })
  onMount(() => whenJobFinishes(() => void refreshCounts()))
</script>

{#snippet link(item: Item)}
  {@const n = item.count?.() ?? 0}
  <a
    href="#/{item.page}"
    class={{ on: route.page === item.page }}
    aria-current={route.page === item.page ? 'page' : undefined}
    title={n ? `${n.toLocaleString()} ${item.what}` : undefined}
  >
    <item.icon size={18} strokeWidth={1.7} />
    {item.label}
    {#if n}<em class="num">{compact(n)}</em>{/if}
  </a>
{/snippet}

<nav aria-label="Pages">
  <a class="brand" href="#/library" title="Cratewise" aria-label="Cratewise">
    <svg viewBox="0 0 28 28" width="28" height="28" aria-hidden="true">
      <rect width="28" height="28" rx="7" />
      <path d="M7.5 12v4M11 8.500v11M14.500 10.500v7M18 7v14M21.500 12.500v3" />
    </svg>
  </a>
  {#each MUSIC as item (item.page)}{@render link(item)}{/each}
  <hr />
  {#each CLEANUP as item (item.page)}{@render link(item)}{/each}
  <span class="space"></span>
  {#if updates.info?.version}
    <button class="update" onclick={() => (updates.open = true)} title="Cratewise {updates.info.version} is available"><Download size={18} strokeWidth={1.7} /> Update</button>
  {/if}
  <a href="#/jobs" class={{ on: route.page === 'jobs' }} aria-current={route.page === 'jobs' ? 'page' : undefined} title={jobText}>
    {#if job}
      <svg viewBox="0 0 20 20" width="18" height="18" class={['ring', { wait: !job.total }]} aria-hidden="true">
        <circle cx="10" cy="10" r="8" />
        <circle cx="10" cy="10" r="8" class="fill" style:stroke-dasharray="{job.total ? (pct / 100) * 50.3 : 14} 50.3" />
      </svg>
      <span class="num">{job.total ? `${Math.floor(pct)} %` : 'Working'}</span>
    {:else}
      <Activity size={18} strokeWidth={1.7} /> Jobs
    {/if}
  </a>
  <a href="#/settings" class={{ on: route.page === 'settings' }} aria-current={route.page === 'settings' ? 'page' : undefined}>
    <Settings size={18} strokeWidth={1.7} /> Settings
  </a>
  <div class="tools">
    <button class="icon" onclick={() => (ui.palette = true)} title="Go to a page, find a track, run an action ({mac ? '⌘' : 'Ctrl'} K)" aria-label="Commands"><Command size={14} /></button>
    <button class="icon" onclick={toggleTheme} title={ui.light ? 'Dark theme' : 'Light theme'} aria-label="Switch theme">
      {#if ui.light}<Moon size={14} />{:else}<Sun size={14} />{/if}
    </button>
  </div>
</nav>

<style>
  nav {
    grid-row: 1 / 3;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: var(--s-1);
    padding: var(--s-4) 0 var(--s-3);
    background: var(--surface);
    border-right: 1px solid var(--border);
    overflow: hidden auto;
    scrollbar-width: none;
  }
  a,
  .update {
    position: relative;
    flex: none;
    width: 62px;
    display: grid;
    justify-items: center;
    gap: var(--s-2);
    padding: var(--s-3) 0 var(--s-2);
    border-radius: var(--radius);
    font-size: var(--t-2);
    line-height: 1.2;
    color: var(--muted);
    text-decoration: none;
    transition: background var(--fast) var(--ease);
  }
  a:hover {
    background: var(--surface-2);
    color: var(--text);
  }
  .on,
  .on:hover {
    background: var(--surface-3);
    color: var(--text);
    font-weight: 600;
  }
  .on::before {
    content: '';
    position: absolute;
    left: -3px;
    top: 9px;
    bottom: 9px;
    width: 3px;
    border-radius: 0 var(--radius-sm) var(--radius-sm) 0;
    background: var(--accent);
  }
  em {
    font-size: var(--t-1);
    position: absolute;
    top: 1px;
    left: 35px;
    min-width: 16px;
    padding: 0 var(--s-2);
    border-radius: var(--r-full);
    font-style: normal;
    font-weight: 600;
    line-height: 1.45;
    text-align: center;
    color: var(--text);
    background: var(--surface-4);
  }
  .brand,
  .brand:hover {
    background: none;
    padding: 0 0 var(--s-4);
  }
  .brand rect {
    fill: var(--text);
  }
  .brand path {
    stroke: var(--surface);
    stroke-width: 2;
    stroke-linecap: round;
  }
  hr {
    flex: none;
    width: 36px;
    margin: var(--s-3) 0;
    border: 0;
    border-top: 1px solid var(--border-strong);
  }
  .space {
    flex: 1;
  }
  .ring circle {
    fill: none;
    stroke: var(--surface-4);
    stroke-width: 2.5;
  }
  .ring .fill {
    stroke: var(--text);
    stroke-linecap: round;
    transform: rotate(-90deg);
    transform-origin: center;
  }
  .wait {
    animation: turn 1.4s linear infinite;
  }
  @keyframes turn {
    to {
      transform: rotate(360deg);
    }
  }
  .tools {
    display: flex;
    flex: none;
  }
  .update {
    color: var(--accent);
    background: none;
  }
</style>
