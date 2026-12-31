<script lang="ts">
  // The Library's search, a few questions in plain words, and the exact filters behind
  // a button. The state is the page address (same names as the API's
  // parameters). Each filter opens the matching chart, and shows what is set as a chip with
  // a remove button.
  import { untrack } from 'svelte'
  import { Search, SlidersHorizontal, X } from '@lucide/svelte'
  import { onDestroy, onMount, type Snippet } from 'svelte'
  import { api, type Counted } from '../lib/api'
  import { formatColor, QUALITY_COLOR, QUALITY_ORDER } from '../lib/charts'
  import {
    bins, bpmChange, bpmRange, byValue, energyChange, energyRange, energyText, facets, rangeText, yearChange, yearRange,
  } from '../lib/facets.svelte'
  import { labelById, labelColor, labelState, loadLabels } from '../lib/labels.svelte'
  import { VERDICTS } from '../lib/format'
  import { genreState } from '../lib/genres.svelte'
  import { showKey } from '../lib/keys'
  import GenreFilter from './GenreFilter.svelte'
  import KeyWheel from './KeyWheel.svelte'
  import PartsFilter from './PartsFilter.svelte'
  import Popover from './Popover.svelte'
  import Select from './Select.svelte'
  import PickBars from './charts/PickBars.svelte'
  import RangeBars from './charts/RangeBars.svelte'

  import RangeSlider from './RangeSlider.svelte'
  import { GROUPS, dims, dimTexts, limitChange, limits, loadDims, usable } from '../lib/space/dims.svelte'
  import { remember, remembered } from '../lib/folds.svelte'

  let { params, onchange, tools }: { params: URLSearchParams; onchange: (p: URLSearchParams) => void; tools: Snippet } = $props()

  // Questions a DJ asks. Each one sets ordinary filters, so they can be changed afterwards.
  const IDEAS: { name: string; hint: string; set: Record<string, string> }[] = [
    { name: 'Warm-up', hint: 'Calm songs up to 122 BPM', set: { bpm_max: '122', energy_max: '0.49999' } },
    { name: 'Peak time', hint: 'Intense songs from 122 BPM', set: { bpm_min: '122', energy_min: '0.7' } },
    { name: 'New releases', hint: 'Released this year or last year', set: { year_min: String(new Date().getFullYear() - 1) } },
    { name: 'Without a genre', hint: 'No genre yet', set: { genre_none: 'true' } },
    { name: 'Without cues', hint: 'Not prepared yet', set: { has_cues: 'false' } },
    { name: 'Needs a better copy', hint: 'The sound is worse than it should be', set: { verdict: 'fake_lossless,low_bitrate,suspicious' } },
  ]
  // One tempo-and-energy idea replaces the other.
  const TOGETHER = ['bpm_min', 'bpm_max', 'energy_min', 'energy_max']
  const isOn = (i: (typeof IDEAS)[number]) => Object.entries(i.set).every(([k, v]) => params.get(k) === v) && TOGETHER.every((k) => !('bpm_min' in i.set || 'bpm_max' in i.set) || (params.get(k) ?? undefined) === i.set[k])
  function pick(i: (typeof IDEAS)[number]) {
    if (isOn(i)) return update(Object.fromEntries(Object.keys(i.set).map((k) => [k, null])))
    const clear = TOGETHER.some((k) => k in i.set) ? Object.fromEntries(TOGETHER.map((k) => [k, null])) : {}
    update({ ...clear, ...i.set })
  }

  const PRESETS: [number, number][] = [[100, 118], [118, 122], [122, 126], [126, 130], [130, 135], [135, 150]]
  const STATUS = [
    { value: '', label: 'In the library' },
    { value: 'unreadable', label: 'Unreadable' },
    { value: 'missing', label: 'Missing from disk' },
    { value: 'cloud_only', label: 'In the cloud only' },
    { value: 'present,unreadable,missing,cloud_only', label: 'All' },
  ]

  let labels = $state<Counted[]>([])
  let q = $state('')
  let qTimer: ReturnType<typeof setTimeout> | undefined

  onDestroy(() => clearTimeout(qTimer))
  onMount(async () => {
    void loadLabels()
    void loadDims()
    labels = await api.get<Counted[]>('/api/tracks/values/label').catch(() => [])
  })

  // Keep the box in sync when the address changes from outside (back button, saved view).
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
    qTimer = setTimeout(() => update({ q }), 200)
  }

  const list = (name: string) => (params.get(name) ?? '').split(',').filter(Boolean)
  const toggle = (name: string, v: string) => {
    const have = list(name)
    update({ [name]: (have.includes(v) ? have.filter((x) => x !== v) : [...have, v]).join(',') || null })
  }
  const compat = $derived(params.has('compatible_with'))
  const keys = $derived(compat ? list('compatible_with') : list('key'))

  function setCompat(on: boolean) {
    const joined = keys.join(',') || null
    update(on ? { compatible_with: joined, key: null } : { key: joined, compatible_with: null })
  }
  const flag = (name: string, on: boolean) => update({ [name]: on ? 'true' : null })
  const text = (e: Event) => (e.target as HTMLInputElement).value
  const checked = (e: Event) => (e.target as HTMLInputElement).checked
  const joinShort = (xs: string[]) => (xs.length > 3 ? `${xs.slice(0, 2).join(', ')} +${xs.length - 2}` : xs.join(', '))

  const bpmText = $derived(rangeText(bpmRange(params)))
  const isPreset = (lo: number, hi: number) => bpmText === `${lo}–${hi}`
  const keyText = $derived(keys.length ? joinShort(keys.map((k) => showKey(k))) + (compat ? ' and mixable' : '') : '')
  const genreText = $derived.by(() => {
    const names = [...list('genre'), ...list('genre_only')].map((g) => genreState.byId.get(Number(g))?.name ?? g)
    const out = list('genre_not').map((g) => `not ${genreState.byId.get(Number(g))?.name ?? g}`)
    if (params.has('genre_none')) names.push('none yet')
    if (params.has('genre_tag')) names.push(`tag “${params.get('genre_tag')}”`)
    const all = [...names, ...out]
    return all.length > 2 ? `${all[0]} +${all.length - 1}` : all.join(', ')
  })
  const soundText = $derived(
    joinShort([
      ...list('format').map((f) => f.toUpperCase()),
      ...(params.get('lossless') === 'true' ? ['Lossless'] : []),
      ...list('verdict').map((v) => VERDICTS[v]?.label ?? v),
    ]),
  )
  const partsText = $derived.by(() => {
    const from = params.get('breaks_min')
    return joinShort([
      ...[['intro_min', 'intro'], ['bass_in_min', 'bass after'], ['outro_min', 'outro']].flatMap(([p, name]) => (params.has(p) ? [`${name} ${params.get(p)}+`] : [])),
      ...(from !== null ? [from === '0' ? 'no breaks' : `${from}${params.has('breaks_max') ? '' : '+'} ${from === '1' ? 'break' : 'breaks'}`] : []),
    ])
  })
  const moreText = $derived(
    joinShort([
      ...(params.has('label') ? [params.get('label')!] : []),
      ...(params.has('has_issues') ? ['With issues'] : []),
      ...(params.has('in_duplicates') ? ['Duplicates'] : []),
      ...(params.has('has_cues') ? [params.get('has_cues') === 'true' ? 'With cues' : 'Without cues'] : []),
      ...(params.has('not_analyzed') ? ['Not analyzed'] : []),
      ...(params.has('status') ? [STATUS.find((s) => s.value === params.get('status'))?.label ?? 'Files'] : []),
    ]),
  )
  const characterText = $derived((void dims.all, joinShort(dimTexts(params))))
  // One group open at a time, first the one with a filter in it. What is measured comes before
  // what the sound models guess.
  const CHARACTER = (['ear', 'groove', 'bass', 'sound', 'course', 'feel'] as const).map((group) => ({ name: GROUPS[group], group }))
  const inGroup = (group: string) => usable().filter((d) => d.group === group)
  const limited = (group: string) => inGroup(group).filter((d) => limits(params, d.key))
  const firstGroup = $derived(CHARACTER.find((c) => limited(c.group).length)?.group)
  const feelText = $derived(joinShort(list('feel').map((id) => labelById(Number(id))?.name ?? '…')))
  let likeTitle = $state('…')
  $effect(() => {
    const id = params.get('like')
    if (!id) return
    api
      .get<{ title: string | null; filename: string }>(`/api/tracks/${id}`)
      .then((t) => (likeTitle = t.title ?? t.filename))
      .catch(() => (likeTitle = 'a song'))
  })
  // Filters no question stands for have to be seen, or the list would be a riddle.
  const own = $derived([...params.keys()].some((k) => !['sort', 'desc', 'track', 'q'].includes(k) && !IDEAS.some((i) => isOn(i) && k in i.set)))
  const shown = $derived(own || remembered('library-filters', false))
  const anyFilter = $derived([...params.keys()].some((k) => !['sort', 'desc', 'track'].includes(k)))

  function reset() {
    q = ''
    const next = new URLSearchParams()
    for (const k of ['sort', 'desc', 'track']) if (params.has(k) && params.get(k) !== 'like') next.set(k, params.get(k)!)
    onchange(next)
  }
  const energies = Array.from({ length: 5 }, (_, i) => `var(--energy-${i + 1})`)
  const f = $derived(facets.all && facets.now ? { all: facets.all, now: facets.now } : null)

  const PROBLEMS = IDEAS[4].set.verdict
</script>

{#snippet between(a: string, b: string, unit: string, min: number, max: number)}
  <div class="between">
    <input type="number" {min} {max} aria-label="{unit} from" placeholder="from" value={params.get(a) ?? ''} onchange={(e) => update({ [a]: text(e) })} />
    <span class="muted">to</span>
    <input type="number" {min} {max} aria-label="{unit} to" placeholder="to" value={params.get(b) ?? ''} onchange={(e) => update({ [b]: text(e) })} />
    <span class="muted">{unit}</span>
  </div>
{/snippet}

<div class="bar">
<div class="search">
  <Search size={18} />
  <input id="search" type="search" placeholder="Search the library" aria-label="Search the library" bind:value={q} oninput={onSearch} />
  {#if q}
    <button class="icon" aria-label="Clear search" onclick={() => ((q = ''), update({ q: null }))}><X size={13} /></button>
  {:else}<kbd>/</kbd>{/if}
</div>
{@render tools()}
</div>

<div class="ideas" role="group" aria-label="Questions">
  {#each IDEAS as i (i.name)}
    <button class="pill" aria-pressed={isOn(i)} title={i.hint} onclick={() => pick(i)}>{i.name}{#if isOn(i)}<X size={14} />{/if}</button>
  {/each}
  {#if !own}<button class="ghost" aria-expanded={shown} onclick={() => remember('library-filters', !shown)}><SlidersHorizontal size={16} /> Filters</button>{/if}
  {#if anyFilter}
    <button class="ghost" onclick={reset} title="Remove the search and all filters">Reset filters</button>
  {/if}
</div>

{#if shown}
<div class="filters" role="group" aria-label="Filters">
  <Popover label="Tempo" empty="Any tempo" value={bpmText} onclear={() => update(bpmChange(null))}>
    <div class="body">
      {#if f}
        <RangeBars data={bins(f.all.bpm, f.now.bpm)} selected={bpmRange(params)} onselect={(r) => update(bpmChange(r))} label="Tempo" name={(x) => `${x} BPM`} color={() => 'var(--wave-low)'} mirror height={110} />
      {/if}
      <div class="presets">
        {#each PRESETS as [lo, hi] (lo)}
          <button class="small" aria-pressed={isPreset(lo, hi)} onclick={() => update(isPreset(lo, hi) ? bpmChange(null) : { bpm_min: String(lo), bpm_max: String(hi) })}>{lo}–{hi}</button>
        {/each}
      </div>
      {@render between('bpm_min', 'bpm_max', 'BPM', 0, 300)}
    </div>
  </Popover>

  <Popover label="Key" empty="Any key" value={keyText} onclear={() => update({ key: null, compatible_with: null })}>
    <div class="body keys">
      <KeyWheel selected={keys} counts={f ? byValue(f.now.key) : null} size={280} onpick={(k) => toggle(compat ? 'compatible_with' : 'key', k)} />
      <label class="opt"><input type="checkbox" checked={compat} disabled={!keys.length} onchange={(e) => setCompat(checked(e))} /> Also keys that mix with these</label>
    </div>
  </Popover>

  <Popover label="Genre" empty="Any genre" value={genreText} onclear={() => update({ genre: null, genre_only: null, genre_not: null, genre_none: null, genre_tag: null })}>
    <GenreFilter {params} {update} />
  </Popover>

  {#if labelState.lists.some((s) => s.labels.some((l) => l.tracks)) || feelText}
    <Popover label="Mood and tags" empty="Any mood or tag" value={feelText} onclear={() => update({ feel: null, feel_all: null })}>
      <div class="body">
        {#each labelState.lists.filter((s) => s.labels.length) as s (s.key)}
          <h2>{s.name}</h2>
          <div class="feels">
            {#each s.labels as l (l.id)}
              <button class="small" aria-pressed={list('feel').includes(String(l.id))} onclick={() => toggle('feel', String(l.id))}><i style:background={labelColor(l)}></i>{l.name}</button>
            {/each}
          </div>
          {#if s.key === 'own' && s.labels.filter((l) => list('feel').includes(String(l.id))).length > 1}
            <label class="opt"><input type="checkbox" checked={params.get('feel_all') === 'true'} onchange={(e) => flag('feel_all', checked(e))} /> Only songs with all of these tags</label>
          {/if}
        {/each}
      </div>
    </Popover>
  {/if}

  <Popover label="Energy" empty="Any energy" value={energyText(energyRange(params))} onclear={() => update(energyChange(null))}>
    <div class="body">
      {#if f}
        <RangeBars data={bins(f.all.energy, f.now.energy, 0, 9)} selected={energyRange(params)} onselect={(r) => update(energyChange(r))} label="Energy" name={(x) => `energy ${energyText([x, x])}`} color={(x) => energies[Math.floor(x / 2)]} every={3} ticks={(x) => (x === 0 ? 'calm' : x === 9 ? 'intense' : '')} height={110} />
      {/if}
      <p class="faint small">Compared with the rest of your library: 10 is your most intense tenth.</p>
    </div>
  </Popover>

  {#if usable().some((d) => d.group !== 'facts') || characterText}
    <Popover label="Character" empty="Any character" value={characterText} onclear={() => update({ dims: null })}>
      <div class="body character">
        <p class="faint small">Compared with your own library: 80–100 % is the top fifth of your songs.</p>
        {#each CHARACTER as c (c.group)}
          {#if inGroup(c.group).length}
            <details name="character" {@attach (el) => untrack(() => void ((el as HTMLDetailsElement).open = firstGroup === c.group))}>
              <summary>{c.name} <small>{limited(c.group).length ? `${limited(c.group).length} set` : inGroup(c.group).length}</small></summary>
              <div class="limits">
                {#if c.group === 'feel'}<p class="faint small">Guessed by the sound models, so trust your ears more.</p>{/if}
                {#each inGroup(c.group) as d (d.key)}
                  <RangeSlider name={d.name} low={d.low} high={d.high} value={limits(params, d.key)} onchange={(v) => update(limitChange(params, d.key, v))} />
                {/each}
              </div>
            </details>
          {/if}
        {/each}
      </div>
    </Popover>
  {/if}

  <Popover label="Sound" empty="Any sound" value={soundText} onclear={() => update({ format: null, lossless: null, verdict: null })}>
    <div class="body">
      {#if f}
        <h2>Quality</h2>
        <PickBars
          label="Quality"
          items={QUALITY_ORDER.filter((v) => byValue(f.all.quality)[v]).map((v) => ({ value: v, label: VERDICTS[v].label, all: byValue(f.all.quality)[v] ?? 0, now: byValue(f.now.quality)[v] ?? 0, color: QUALITY_COLOR[v] }))}
          selected={list('verdict')}
          onpick={(v) => toggle('verdict', v)}
        />
        <label class="opt"><input type="checkbox" checked={list('verdict').toSorted().join() === PROBLEMS} onchange={(e) => update({ verdict: checked(e) ? PROBLEMS : null })} /> Everything with a sound problem</label>
        <h2>Format</h2>
        <PickBars
          label="Format"
          items={f.all.format.toSorted((a, b) => b.n - a.n).map((x) => ({ value: x.value, label: x.value.toUpperCase(), all: x.n, now: byValue(f.now.format)[x.value] ?? 0, color: formatColor(x.value) }))}
          selected={list('format')}
          onpick={(v) => toggle('format', v)}
        />
      {/if}
      <label class="opt"><input type="checkbox" checked={params.get('lossless') === 'true'} onchange={(e) => flag('lossless', checked(e))} /> Lossless only</label>
    </div>
  </Popover>

  <Popover label="Parts" empty="Intro and breaks" value={partsText} onclear={() => update({ intro_min: null, bass_in_min: null, outro_min: null, breaks_min: null, breaks_max: null })}>
    <PartsFilter {params} {update} />
  </Popover>

  <Popover label="Year" empty="Any year" value={rangeText(yearRange(params))} onclear={() => update(yearChange(null))}>
    <div class="body">
      {#if f?.all.year.length}
        <RangeBars data={bins(f.all.year, f.now.year)} selected={yearRange(params)} onselect={(r) => update(yearChange(r))} label="Year released" color={() => 'var(--wave-mid)'} height={110} />
      {/if}
      {@render between('year_min', 'year_max', '', 1900, 2100)}
    </div>
  </Popover>

  <Popover
    label="More"
    value={moreText}
    onclear={() => update({ label: null, has_issues: null, in_duplicates: null, not_analyzed: null, has_cues: null, status: null })}
  >
    <div class="body">
      <div class="field"><span class="muted">Label</span>
        <Select
          wide filter
          label="Label"
          value={params.get('label') ?? ''}
          options={[{ value: '', label: 'Any label' }, ...labels.map((l) => ({ value: l.value, label: l.value, hint: String(l.n) }))]}
          onchange={(v) => update({ label: v })}
        />
      </div>
      <div class="field"><span class="muted">Files</span>
        <Select wide label="Files" value={params.get('status') ?? ''} options={STATUS} onchange={(v) => update({ status: v })} />
      </div>
      {#each [['has_issues', 'With open issues'], ['in_duplicates', 'Owned more than once'], ['not_analyzed', 'Not analyzed yet']] as [name, what] (name)}
        <label class="opt"><input type="checkbox" checked={params.get(name) === 'true'} onchange={(e) => flag(name, checked(e))} /> {what}</label>
      {/each}
      <label class="opt"><input type="checkbox" checked={params.get('has_cues') === 'true'} onchange={(e) => flag('has_cues', checked(e))} /> With cues</label>
    </div>
  </Popover>

  {#if params.has('like')}
    <button class="chip" onclick={() => update({ like: null, sort: params.get('sort') === 'like' ? null : params.get('sort') })} title="Remove this filter">Sounds like “{likeTitle}” <X size={13} /></button>
  {/if}
  {#if params.has('sound_box')}
    <button class="chip" onclick={() => update({ sound_box: null })} title="Remove this filter">Part of the sound map <X size={13} /></button>
  {/if}

</div>
{/if}

<style>
  .chip {
    background: var(--accent-soft);
    max-width: 260px;
    overflow: hidden;
    white-space: nowrap;
  }
  .bar,
  .ideas,
  .filters {
    display: flex;
    align-items: center;
    padding: 0 var(--s-6);
  }
  .bar {
    gap: var(--s-4);
    padding-top: var(--s-6);
  }
  .ideas {
    flex-wrap: wrap;
    gap: var(--s-3);
    padding-block: var(--s-5) var(--s-4);
  }
  .filters {
    flex-wrap: wrap;
    gap: var(--s-1) var(--s-2);
    padding-inline: var(--s-5);
    padding-bottom: var(--s-4);
  }
  .pill {
    border-radius: var(--r-full);
    background: none;
    box-shadow: inset 0 0 0 1px var(--border-strong);
    color: var(--muted);
  }
  .pill[aria-pressed='true'] {
    background: var(--accent-row);
    box-shadow: inset 0 0 0 1px var(--accent);
    color: var(--text);
  }
  .search {
    position: relative;
    flex: 1;
    max-width: 520px;
    min-width: 160px;
    margin-right: auto;
    display: flex;
    align-items: center;
    color: var(--faint);
  }
  .search > :global(svg) {
    position: absolute;
    left: var(--s-5);
    pointer-events: none;
  }
  .search input {
    width: 100%;
    min-height: var(--control-l);
    padding-left: calc(var(--s-8) + var(--s-4));
    padding-right: var(--s-8);
    font-size: var(--t-3);
  }
  .search kbd,
  .search button {
    position: absolute;
    right: var(--s-4);
  }
  .body {
    width: 330px;
    display: grid;
    gap: var(--s-5);
  }
  .keys {
    width: 280px;
  }
  .character {
    max-height: 60vh;
    padding-right: var(--s-4);
    overflow: auto;
  }
  h2 {
    margin: 0 0 calc(var(--s-3) * -1);
    font-size: var(--t-2);
    color: var(--muted);
  }
  summary {
    min-height: var(--control);
    align-content: center;
    font-weight: 600;
    cursor: pointer;
  }
  summary small {
    float: right;
    font-weight: 400;
    color: var(--muted);
  }
  .limits {
    display: grid;
    gap: var(--s-5);
    padding: var(--s-3) 0 var(--s-4);
  }
  .presets {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: var(--s-2);
  }
  .feels {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-2);
  }
  .feels i {
    width: 8px;
    height: 8px;
    border-radius: 50%;
  }
  .feels button[aria-pressed='true'],
  .presets button[aria-pressed='true'] {
    background: var(--accent-soft);
    box-shadow: inset 0 0 0 1px var(--accent);
  }
  .between {
    display: flex;
    align-items: center;
    gap: var(--s-4);
  }
  .between input {
    width: 84px;
  }
  .opt {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    cursor: pointer;
  }
  .field {
    display: grid;
    grid-template-columns: 52px 1fr;
    align-items: center;
  }
  p {
    margin: 0;
  }
</style>
