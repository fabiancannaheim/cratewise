<script lang="ts">
  // Library filters. The state is the URL's query (same names as the API's parameters).
  import { onMount } from 'svelte'
  import { api, type Counted } from '../lib/api'
  import { VERDICTS } from '../lib/format'
  import { showKey } from '../lib/keys'
  import KeyWheel from './KeyWheel.svelte'

  let { params, onchange }: { params: URLSearchParams; onchange: (p: URLSearchParams) => void } = $props()

  const BPM_CHIPS: [number, number][] = [
    [100, 118],
    [118, 122],
    [122, 126],
    [126, 130],
    [130, 135],
    [135, 150],
  ]

  let formats = $state<Counted[]>([])
  let labels = $state<Counted[]>([])
  let genres = $state<Counted[]>([])
  let open = $state<'key' | 'format' | 'more' | null>(null)
  let q = $state('')
  let qTimer: ReturnType<typeof setTimeout> | undefined

  onMount(async () => {
    ;[formats, labels, genres] = await Promise.all([
      api.get<Counted[]>('/api/tracks/values/ext'),
      api.get<Counted[]>('/api/tracks/values/label'),
      api.get<Counted[]>('/api/tracks/values/genre_tag'),
    ])
  })

  // Keep the box in sync when the URL changes from outside (back button, saved view).
  $effect(() => {
    const fromUrl = params.get('q') ?? ''
    if (document.activeElement?.id !== 'search') q = fromUrl
  })

  function update(changes: Record<string, string | null>) {
    const next = new URLSearchParams(params)
    for (const [k, v] of Object.entries(changes)) {
      if (v === null || v === '') next.delete(k)
      else next.set(k, v)
    }
    onchange(next)
  }

  function onSearch() {
    clearTimeout(qTimer)
    qTimer = setTimeout(() => update({ q }), 250)
  }

  const list = (name: string) => (params.get(name) ?? '').split(',').filter(Boolean)
  const compat = $derived(params.has('compatible_with'))
  const keys = $derived(compat ? list('compatible_with') : list('key'))
  const fmts = $derived(list('format'))

  function toggleKey(code: string) {
    const next = keys.includes(code) ? keys.filter((k) => k !== code) : [...keys, code]
    update(compat ? { compatible_with: next.join(',') || null } : { key: next.join(',') || null })
  }

  function setCompat(on: boolean) {
    const joined = keys.join(',') || null
    update(on ? { compatible_with: joined, key: null } : { key: joined, compatible_with: null })
  }

  function toggleFormat(ext: string) {
    const next = fmts.includes(ext) ? fmts.filter((f) => f !== ext) : [...fmts, ext]
    update({ format: next.join(',') || null })
  }

  function bpmChip(lo: number, hi: number) {
    const active = params.get('bpm_min') === String(lo) && params.get('bpm_max') === String(hi)
    update(active ? { bpm_min: null, bpm_max: null } : { bpm_min: String(lo), bpm_max: String(hi) })
  }

  function flag(name: string, checked: boolean) {
    update({ [name]: checked ? 'true' : null })
  }

  const moreCount = $derived(
    ['has_issues', 'in_duplicates', 'not_analyzed', 'status', 'year_min', 'year_max', 'label', 'genre'].filter((k) =>
      params.has(k),
    ).length,
  )
  const anyFilter = $derived([...params.keys()].some((k) => !['sort', 'desc', 'track'].includes(k)))

  function reset() {
    q = ''
    const next = new URLSearchParams()
    for (const k of ['sort', 'desc']) if (params.has(k)) next.set(k, params.get(k)!)
    onchange(next)
  }

  function closeOnOutside(e: MouseEvent) {
    if (open && !(e.target as Element).closest('.pop-wrap')) open = null
  }
</script>

<svelte:window onclick={closeOnOutside} onkeydown={(e) => e.key === 'Escape' && (open = null)} />

<div class="bar">
  <input
    id="search"
    class="search"
    type="search"
    placeholder="Search artist, title, label, file…"
    bind:value={q}
    oninput={onSearch}
  />

  <div class="bpm">
    <span class="muted">BPM</span>
    <input
      type="number"
      min="0"
      max="300"
      placeholder="from"
      value={params.get('bpm_min') ?? ''}
      onchange={(e) => update({ bpm_min: (e.target as HTMLInputElement).value })}
    />
    <input
      type="number"
      min="0"
      max="300"
      placeholder="to"
      value={params.get('bpm_max') ?? ''}
      onchange={(e) => update({ bpm_max: (e.target as HTMLInputElement).value })}
    />
    {#each BPM_CHIPS as [lo, hi] (lo)}
      <button class={['chip', { on: params.get('bpm_min') === String(lo) && params.get('bpm_max') === String(hi) }]}
        onclick={() => bpmChip(lo, hi)}>{lo}–{hi}</button
      >
    {/each}
  </div>

  <div class="pop-wrap">
    <button class={{ on: keys.length > 0 }} onclick={() => (open = open === 'key' ? null : 'key')}>
      Key{keys.length ? `: ${keys.map((k) => showKey(k)).join(', ')}${compat ? ' +compatible' : ''}` : ''} ▾
    </button>
    {#if open === 'key'}
      <div class="pop card">
        <KeyWheel selected={keys} onpick={toggleKey} />
        <label
          ><input type="checkbox" checked={compat} onchange={(e) => setCompat((e.target as HTMLInputElement).checked)} />
          Also compatible keys (±1, relative major/minor)</label
        >
        <button class="small" disabled={!keys.length} onclick={() => update({ key: null, compatible_with: null })}
          >Clear keys</button
        >
      </div>
    {/if}
  </div>

  <div class="pop-wrap">
    <button class={{ on: fmts.length > 0 }} onclick={() => (open = open === 'format' ? null : 'format')}>
      Format{fmts.length ? `: ${fmts.join(', ').toUpperCase()}` : ''} ▾
    </button>
    {#if open === 'format'}
      <div class="pop card list">
        {#each formats as f (f.value)}
          <label
            ><input type="checkbox" checked={fmts.includes(f.value)} onchange={() => toggleFormat(f.value)} />
            {f.value.toUpperCase()} <span class="muted">{f.n.toLocaleString()}</span></label
          >
        {/each}
      </div>
    {/if}
  </div>

  <label class="inline"
    ><input
      type="checkbox"
      checked={params.get('lossless') === 'true'}
      onchange={(e) => flag('lossless', (e.target as HTMLInputElement).checked)}
    /> Lossless only</label
  >

  <select
    value={params.get('verdict') ?? ''}
    onchange={(e) => update({ verdict: (e.target as HTMLSelectElement).value })}
    aria-label="Quality"
  >
    <option value="">Any quality</option>
    <option value="fake_lossless,low_bitrate,suspicious">Any problem</option>
    {#each Object.entries(VERDICTS) as [v, info] (v)}
      <option value={v}>{info.label}</option>
    {/each}
  </select>

  <div class="pop-wrap">
    <button class={{ on: moreCount > 0 }} onclick={() => (open = open === 'more' ? null : 'more')}>
      More{moreCount ? ` (${moreCount})` : ''} ▾
    </button>
    {#if open === 'more'}
      <div class="pop card more">
        <label
          ><input
            type="checkbox"
            checked={params.get('has_issues') === 'true'}
            onchange={(e) => flag('has_issues', (e.target as HTMLInputElement).checked)}
          /> Has issues</label
        >
        <label
          ><input
            type="checkbox"
            checked={params.get('in_duplicates') === 'true'}
            onchange={(e) => flag('in_duplicates', (e.target as HTMLInputElement).checked)}
          /> In a duplicate group</label
        >
        <label
          ><input
            type="checkbox"
            checked={params.get('not_analyzed') === 'true'}
            onchange={(e) => flag('not_analyzed', (e.target as HTMLInputElement).checked)}
          /> Not analyzed yet</label
        >
        <div class="row">
          <span>Files</span>
          <select
            value={params.get('status') ?? ''}
            onchange={(e) => update({ status: (e.target as HTMLSelectElement).value })}
          >
            <option value="">Present</option>
            <option value="unreadable">Unreadable</option>
            <option value="missing">Missing (gone from disk)</option>
            <option value="cloud_only">Cloud only (not downloaded)</option>
            <option value="present,unreadable,missing,cloud_only">All</option>
          </select>
        </div>
        <div class="row">
          <span>Year</span>
          <input
            type="number"
            placeholder="from"
            value={params.get('year_min') ?? ''}
            onchange={(e) => update({ year_min: (e.target as HTMLInputElement).value })}
          />
          <input
            type="number"
            placeholder="to"
            value={params.get('year_max') ?? ''}
            onchange={(e) => update({ year_max: (e.target as HTMLInputElement).value })}
          />
        </div>
        <div class="row">
          <span>Label</span>
          <input
            list="labels"
            value={params.get('label') ?? ''}
            onchange={(e) => update({ label: (e.target as HTMLInputElement).value })}
          />
        </div>
        <div class="row">
          <span>Genre</span>
          <input
            list="genres"
            value={params.get('genre') ?? ''}
            onchange={(e) => update({ genre: (e.target as HTMLInputElement).value })}
          />
        </div>
        <datalist id="labels">
          {#each labels as l (l.value)}<option value={l.value}></option>{/each}
        </datalist>
        <datalist id="genres">
          {#each genres as g (g.value)}<option value={g.value}></option>{/each}
        </datalist>
      </div>
    {/if}
  </div>

  {#if anyFilter}
    <button class="link" onclick={reset}>Reset filters</button>
  {/if}
</div>

<style>
  .bar {
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem 0.75rem;
    align-items: center;
  }
  .search {
    width: 260px;
  }
  .bpm {
    display: flex;
    gap: 0.3rem;
    align-items: center;
  }
  .bpm input {
    width: 64px;
  }
  .chip {
    padding: 0.15rem 0.45rem;
    font-size: 0.85rem;
  }
  .on {
    border-color: var(--accent);
    color: var(--accent);
  }
  .pop-wrap {
    position: relative;
  }
  .pop {
    position: absolute;
    top: calc(100% + 4px);
    left: 0;
    z-index: 20;
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
    padding: 0.75rem;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.35);
    min-width: 200px;
  }
  .pop.list {
    max-height: 320px;
    overflow: auto;
    gap: 0.25rem;
  }
  .pop.more {
    width: 300px;
  }
  .row {
    display: grid;
    grid-template-columns: 50px 1fr 1fr;
    gap: 0.4rem;
    align-items: center;
  }
  .row input:only-of-type,
  .row select {
    grid-column: span 2;
  }
  .inline {
    display: flex;
    gap: 0.3rem;
    align-items: center;
    white-space: nowrap;
  }
  label {
    cursor: pointer;
  }
</style>
