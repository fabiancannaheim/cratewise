<script lang="ts">
  import PageHeader from '../components/PageHeader.svelte'
  import { RefreshCw } from '@lucide/svelte'
  import { toast } from '../lib/toast.svelte'
  import { onMount } from 'svelte'
  import { api, errorText, type IssueItem, type IssueKind } from '../lib/api'
  import * as f from '../lib/format'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { play, player, type Neighbours, type Playing } from '../lib/player.svelte'
  import PlayIcon from '../components/PlayIcon.svelte'
  import { quarantineTracks } from '../lib/quarantine.svelte'
  import { href, replaceParams, route } from '../lib/router.svelte'

  const PAGE = 200

  let kinds = $state<IssueKind[]>([])
  let items = $state<IssueItem[]>([])

  const asPlaying = (i: IssueItem): Playing => ({
    id: i.track_id, artist: i.artist, title: i.title, mix: i.mix, duration_s: i.duration_s,
  }) // prettier-ignore
  const neighbours: Neighbours = (id, step) => {
    const playable = items.filter((x) => x.kind !== 'missing_file')
    const k = playable.findIndex((x) => x.track_id === id)
    return k < 0 || !playable[k + step] ? undefined : asPlaying(playable[k + step])
  }
  let total = $state(0)
  let selected = $state(new Set<number>())
  let loading = $state(false)

  const kind = $derived(route.params.get('kind') ?? '')
  const status = $derived(route.params.get('status') === 'ignored' ? 'ignored' : 'open')
  const current = $derived(kinds.find((k) => k.kind === kind))

  function say(text: string, error = false) {
    toast(text, { tone: error ? 'error' : 'ok' })
  }

  async function loadKinds() {
    try {
      kinds = await api.get<IssueKind[]>('/api/issues/summary')
    } catch (e) {
      say(errorText(e), true)
    }
  }

  async function load(append = false) {
    loading = true
    try {
      const page = await api.get<{ items: IssueItem[]; total: number }>('/api/issues', {
        kind: kind || null,
        status,
        limit: PAGE,
        offset: append ? items.length : 0,
      })
      items = append ? [...items, ...page.items] : page.items
      total = page.total
      if (!append) selected = new Set()
    } catch (e) {
      say(errorText(e), true)
    } finally {
      loading = false
    }
  }

  $effect(() => {
    void [kind, status]
    load()
  })

  onMount(() => {
    loadKinds()
    return whenJobFinishes(() => {
      loadKinds()
      load()
    })
  })

  function go(next: { kind?: string; status?: string }) {
    const p = new URLSearchParams(route.params)
    for (const [k, v] of Object.entries(next)) {
      if (v) p.set(k, v)
      else p.delete(k)
    }
    replaceParams(p)
  }

  function toggle(id: number) {
    const next = new Set(selected)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    selected = next
  }

  function toggleAll() {
    selected = selected.size === items.length ? new Set() : new Set(items.map((i) => i.id))
  }

  async function setStatus(ids: number[], next: 'open' | 'ignored') {
    try {
      await api.put('/api/issues/status', { ids, status: next })
      items = items.filter((i) => !ids.includes(i.id))
      total -= ids.length
      selected = new Set()
      loadKinds()
      say(next === 'ignored' ? `Ignored ${ids.length}. They stay hidden, even after the next check.` : 'Shown again.')
    } catch (e) {
      say(errorText(e), true)
    }
  }

  function quarantineSelected() {
    const trackIds = [...new Set(items.filter((i) => selected.has(i.id)).map((i) => i.track_id))]
    quarantineTracks(trackIds, () => load())
  }

  async function recheck() {
    try {
      await api.post('/api/jobs', { kind: 'find_issues' })
      say('Checking: see the status bar.')
    } catch (e) {
      say(errorText(e), true)
    }
  }

  const countFor = (k: IssueKind) => (status === 'open' ? k.open : k.ignored)
  const sevTone: Record<string, string> = { problem: 'bad', warning: 'warn', info: 'muted' }
  const totalOpen = $derived(kinds.reduce((s, k) => s + k.open, 0))
  const totalIgnored = $derived(kinds.reduce((s, k) => s + k.ignored, 0))
</script>

<div class="page issues">
  <PageHeader title="Issues" subtitle="Files that need attention: missing tags, low quality, unreadable files.">
    <button onclick={recheck}><RefreshCw size={15} /> Check again</button>
  </PageHeader>

  <div class="tabs">
    <button class={{ active: !kind }} onclick={() => go({ kind: '' })}
      >All <span class="muted">{f.count(status === 'open' ? totalOpen : totalIgnored)}</span></button
    >
    {#each kinds as k (k.kind)}
      {#if countFor(k) || kind === k.kind}
        <button class={{ active: kind === k.kind }} onclick={() => go({ kind: k.kind })}>
          <span class="dot tone-{sevTone[k.severity]}">●</span>
          {k.label} <span class="muted">{f.count(countFor(k))}</span>
        </button>
      {/if}
    {/each}
    <span class="spacer"></span>
    <label class="small">
      <input type="checkbox" checked={status === 'ignored'} onchange={(e) => go({ status: (e.target as HTMLInputElement).checked ? 'ignored' : '' })} />
      Show ignored
    </label>
  </div>

  <div class="toolbar">
    <span><strong>{f.count(total)}</strong> {status === 'ignored' ? 'ignored ' : ''}issue{total === 1 ? '' : 's'}{current ? `: ${current.label}` : ''}</span>
    {#if selected.size}
      <span class="muted">· {selected.size} selected</span>
      {#if status === 'open'}
        <button class="small" onclick={() => setStatus([...selected], 'ignored')}>Ignore</button>
        <button class="small" onclick={quarantineSelected}>Quarantine…</button>
      {:else}
        <button class="small" onclick={() => setStatus([...selected], 'open')}>Show again</button>
      {/if}
    {/if}
  </div>

  <div class="table-wrap">
    <table class="plain">
      <thead>
        <tr>
          <th><input type="checkbox" checked={items.length > 0 && selected.size === items.length} onchange={toggleAll} aria-label="Select all" /></th>
          <th></th>
          <th>Track</th>
          <th>Problem</th>
          <th>Format</th>
          <th></th>
        </tr>
      </thead>
      <tbody>
        {#each items as i (i.id)}
          <tr class={{ sel: selected.has(i.id) }}>
            <td><input type="checkbox" checked={selected.has(i.id)} onchange={() => toggle(i.id)} aria-label="Select" /></td>
            <td>
              <button
                class="playbtn"
                onclick={() => play(asPlaying(i), { list: neighbours })}
                disabled={i.kind === 'missing_file'}
                title="Listen"><PlayIcon playing={player.track?.id === i.track_id && player.playing} size={12} /></button
              >
            </td>
            <td class="track">
              <div>{i.artist || '?'} – {i.title || i.filename}{i.mix ? ` (${i.mix})` : ''}</div>
              <div class="mono path" title={i.path}>{i.path}</div>
            </td>
            <td>
              <span class="dot tone-{sevTone[i.severity]}" title={i.severity}>●</span>
              {i.details.text ?? i.kind}
            </td>
            <td class="nowrap">{(i.ext ?? '').toUpperCase()} {i.bitrate_kbps ? `${i.bitrate_kbps} kbps` : ''}</td>
            <td class="nowrap">
              <a class="small" href={href('library', { track: i.track_id })}>Details</a>
              {#if status === 'open'}
                <button class="small link" onclick={() => setStatus([i.id], 'ignored')}>Ignore</button>
              {:else}
                <button class="small link" onclick={() => setStatus([i.id], 'open')}>Show again</button>
              {/if}
            </td>
          </tr>
        {:else}
          {#if !loading}
            <tr><td colspan="6" class="muted">{status === 'open' ? 'No issues here.' : 'Nothing ignored.'}</td></tr>
          {/if}
        {/each}
      </tbody>
    </table>
    {#if items.length < total}
      <button disabled={loading} onclick={() => load(true)}>Show more ({f.count(total - items.length)} left)</button>
    {/if}
  </div>
</div>

<style>
  .issues {
    display: flex;
    flex-direction: column;
    height: 100%;
  }
  .tabs,
  .toolbar {
    display: flex;
    align-items: center;
    gap: 0.4rem;
  }
  .spacer {
    flex: 1;
  }
  .tabs {
    flex-wrap: wrap;
    margin: 0.8rem 0 0.5rem;
  }
  .tabs button.active {
    border-color: var(--accent);
    color: var(--accent);
  }
  .toolbar {
    margin-bottom: 0.4rem;
    min-height: 28px;
  }
  .small {
    font-size: 0.85rem;
  }
  .table-wrap {
    overflow: auto;
    flex: 1;
    min-height: 0;
  }
  .track {
    max-width: 420px;
  }
  .track > div {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .path {
    font-size: 0.78rem;
    color: var(--muted);
  }
  .nowrap {
    white-space: nowrap;
  }
  .dot {
    font-size: 0.7rem;
  }
  tr.sel td {
    background: color-mix(in srgb, var(--accent) 12%, transparent);
  }
  .playbtn {
    border: none;
    background: none;
    padding: 0 0.2rem;
    color: var(--muted);
  }
  .playbtn:hover {
    color: var(--accent);
  }
</style>
