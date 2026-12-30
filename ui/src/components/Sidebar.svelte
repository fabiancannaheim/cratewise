<script lang="ts">
  // The menu: every page by name, with what waits there. The cleanup pages and the two pages
  // about what Cratewise did fold away until one of them is open.
  import { Activity, AudioWaveform, Command, Download, Ear, LayoutDashboard, Library, ListMusic, Moon, Network, Orbit, Settings, Sparkles, Sun, Tags, Usb, Users } from '@lucide/svelte'
  import type { Component } from 'svelte'
  import { onMount } from 'svelte'
  import { counts, refreshCounts } from '../lib/counts.svelte'
  import { activeJob, eta, jobState, JOB_LABELS, whenJobFinishes } from '../lib/jobs.svelte'
  import { route } from '../lib/router.svelte'
  import { updates } from '../lib/updates.svelte'
  import { toggleTheme, ui } from '../lib/ui.svelte'

  const mac = /Mac|iPhone|iPad/.test(navigator.platform)
  type Page = { page: string; label: string; count?: () => number; what?: string }
  type Item = Page & { icon: Component<{ size?: number; strokeWidth?: number }>; parts?: Page[] }
  const PAGES: Item[] = [
    { page: 'overview', label: 'Overview', icon: LayoutDashboard },
    { page: 'library', label: 'Library', icon: Library },
    { page: 'playlists', label: 'Playlists', icon: ListMusic, count: () => counts.toCheck, what: 'songs to check' },
    { page: 'usb', label: 'USB stick', icon: Usb },
    { page: 'info', label: 'Song info', icon: Tags },
    {
      page: 'judge', label: 'Your ear', icon: Ear, count: () => counts.review, what: 'questions for you',
      parts: [
        { page: 'review', label: 'Answer', count: () => counts.review, what: 'questions for you' },
        { page: 'games', label: 'Shape' },
        { page: 'ear', label: 'Teach' },
        { page: 'yardstick', label: 'Test' },
      ],
    },
    {
      page: 'duplicates', label: 'Clean up', icon: Sparkles, count: () => counts.duplicates + counts.issues, what: 'duplicates and issues',
      parts: [
        { page: 'duplicates', label: 'Duplicates', count: () => counts.duplicates, what: 'songs owned more than once' },
        { page: 'upgrades', label: 'Upgrades' },
        { page: 'issues', label: 'Issues', count: () => counts.issues, what: 'open issues' },
        { page: 'tidy', label: 'Folders' },
      ],
    },
    { page: 'genres', label: 'Genres', icon: Network },
    { page: 'friends', label: 'Friends', icon: Users },
    { page: 'samples', label: 'Samples', icon: Orbit },
    { page: 'studio', label: 'Studio', icon: AudioWaveform },
  ]
  const ACTIVITY: Item = {
    page: 'jobs', label: 'Activity', icon: Activity,
    parts: [{ page: 'jobs', label: 'Jobs' }, { page: 'history', label: 'History' }],
  }
  // Pages without a line of their own belong to one of these.
  const HOME: Record<string, string> = {
    anatomy: 'overview', setup: 'overview', album: 'library', cues: 'library', sound: 'library', friend: 'friends', share: 'friends', shopping: 'friends',
    set: 'playlists', flight: 'playlists', bags: 'games', views: 'review', trust: 'info',
  }
  const at = $derived(HOME[route.page] ?? route.page)
  const inside = (item: Item) => !!item.parts && (item.page === at || item.parts.some((p) => p.page === at))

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

{#snippet count(p: Page)}
  {@const n = p.count?.() ?? 0}
  {#if n}<em class="num" title="{n.toLocaleString()} {p.what}">{compact(n)}<span class="sr-only"> {p.what}</span></em>{/if}
{/snippet}

{#snippet link(item: Item)}
  {@const open = inside(item)}
  {@const here = at === item.page && !item.parts?.some((p) => p.page === at)}
  <a href="#/{item.page}" class={{ on: here, open }} aria-current={here ? 'page' : undefined}>
    {#if item === ACTIVITY && job}
      <svg viewBox="0 0 20 20" width="20" height="20" class={['ring', { wait: !job.total }]} aria-hidden="true">
        <circle cx="10" cy="10" r="8" />
        <circle cx="10" cy="10" r="8" class="fill" style:stroke-dasharray="{job.total ? (pct / 100) * 50.3 : 14} 50.3" />
      </svg>
    {:else}<item.icon size={20} strokeWidth={1.7} />{/if}
    <span class="clip">{item.label}</span>
    {#if item === ACTIVITY && job}<em class="num" title={jobText}>{job.total ? `${Math.floor(pct)} %` : 'Working'}</em>{:else if !open}{@render count(item)}{/if}
  </a>
  {#if open}
    <div class="parts" role="group" aria-label={item.label}>
      {#each item.parts! as p (p.page)}
        <a href="#/{p.page}" class={{ on: at === p.page }} aria-current={at === p.page ? 'page' : undefined}><span class="clip">{p.label}</span>{@render count(p)}</a>
      {/each}
    </div>
  {/if}
{/snippet}

<nav aria-label="Pages">
  <a class="brand" href="#/library" aria-label="Cratewise">
    <svg viewBox="0 0 28 28" width="28" height="28" aria-hidden="true">
      <rect width="28" height="28" rx="7" />
      <path d="M7.5 12v4M11 8.500v11M14.500 10.500v7M18 7v14M21.500 12.500v3" />
    </svg>
    Cratewise
  </a>
  <div class="pages">{#each PAGES as item (item.page)}{@render link(item)}{/each}</div>
  {#if updates.info?.version}
    <button class="update" onclick={() => (updates.open = true)} title="Cratewise {updates.info.version} is available"><Download size={20} strokeWidth={1.7} /> Update</button>
  {/if}
  {@render link(ACTIVITY)}
  {@render link({ page: 'settings', label: 'Settings', icon: Settings })}
  <div class="tools">
    <button class="ghost find" onclick={() => (ui.palette = true)} title="Go to a page, find a song, run an action"><Command size={16} /> Find <kbd>{mac ? '⌘' : 'Ctrl'} K</kbd></button>
    <button class="icon" onclick={toggleTheme} title={ui.light ? 'Dark theme' : 'Light theme'} aria-label="Switch theme">
      {#if ui.light}<Moon size={16} />{:else}<Sun size={16} />{/if}
    </button>
  </div>
</nav>

<style>
  nav {
    grid-row: 1 / 3;
    display: flex;
    flex-direction: column;
    gap: var(--s-1);
    padding: var(--s-5) var(--s-4) var(--s-4);
    background: var(--surface);
    overflow: hidden;
  }
  /* In a low window only the pages scroll: Settings and Find stay in reach. */
  .pages {
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: var(--s-1);
    min-height: 0;
    margin: 0 calc(-1 * var(--s-4)) var(--s-3);
    padding: var(--s-1) var(--s-4);
    overflow: hidden auto;
    scrollbar-width: thin;
  }
  a,
  .update {
    flex: none;
    display: flex;
    align-items: center;
    justify-content: flex-start;
    gap: var(--s-5);
    min-height: calc(var(--control) + 4px);
    padding: 0 var(--s-5);
    border-radius: var(--radius-lg);
    font-size: var(--t-3);
    color: var(--muted);
    text-decoration: none;
    transition: background var(--fast) var(--ease);
  }
  a:hover {
    background: var(--surface-2);
    color: var(--text);
  }
  .open {
    color: var(--text);
  }
  .on,
  .on:hover {
    background: var(--surface-3);
    color: var(--text);
    font-weight: 600;
  }
  .clip {
    flex: 1;
  }
  .parts {
    display: grid;
    gap: var(--s-1);
    margin-bottom: var(--s-3);
  }
  .parts a {
    min-height: var(--control);
    padding-left: var(--s-9);
    font-size: var(--t-2);
  }
  em {
    font-size: var(--t-1);
    font-style: normal;
    font-weight: 600;
    color: var(--muted);
  }
  .on em {
    color: var(--text);
  }
  .brand,
  .brand:hover {
    background: none;
    margin-bottom: var(--s-6);
    padding: 0 var(--s-4);
    color: var(--text);
    font-weight: 700;
  }
  .brand rect {
    fill: var(--text);
  }
  .brand path {
    stroke: var(--surface);
    stroke-width: 2;
    stroke-linecap: round;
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
    margin-top: var(--s-4);
  }
  .find {
    flex: 1;
    justify-content: flex-start;
  }
  .find kbd {
    margin-left: auto;
  }
  .update {
    color: var(--accent);
    background: none;
  }
</style>
