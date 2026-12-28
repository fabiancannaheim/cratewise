<script lang="ts">
  // Better copies that came in (M21, D-094): what you have, what is there now, and both to be heard
  // at the same moment. One click swaps them; playlists, cues and your edits move along.
  import { ArrowRight, AudioLines, CircleArrowUp, ExternalLink, PanelRightOpen, ShoppingBag, Sparkles } from '@lucide/svelte'
  import { SvelteMap } from 'svelte/reactivity'
  import { api, errorText, type Upgrade, type UpgradeFile, type WantedCopy } from '../lib/api'
  import * as f from '../lib/format'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { currentTime, play, player } from '../lib/player.svelte'
  import { planUpgrades } from '../lib/quarantine.svelte'
  import { href } from '../lib/router.svelte'
  import Artwork from '../components/Artwork.svelte'
  import Dialog from '../components/Dialog.svelte'
  import EmptyState from '../components/EmptyState.svelte'
  import Loading from '../components/Loading.svelte'
  import PageHeader from '../components/PageHeader.svelte'
  import PlayIcon from '../components/PlayIcon.svelte'
  import Proof from '../components/Proof.svelte'

  const PAGE = 100
  type Level = Upgrade['level']
  const GROUPS: { level: Level; title: string; text: string }[] = [
    { level: 'ready', title: 'Ready to swap', text: 'The same recording, and better in everything that was measured.' },
    { level: 'look', title: 'Have a look first', text: 'Probably better, but something is different. Listen, then tick the ones you want.' },
    { level: 'no', title: 'No better', text: 'You were looking for a better copy of these. One came in, but it doesn’t help. They stay on your shopping list.' },
  ]
  const PROBLEMS: Record<string, [string, string]> = {
    fake_lossless: ['fake lossless', 'fake lossless'],
    low_bitrate: ['low bitrate', 'low bitrate'],
    truncated: ['cut off', 'cut off'],
    dropouts: ['with dropouts', 'with dropouts'],
  }

  let items = $state<Upgrade[] | null>(null)
  let done = $state<{ files: number; was: Record<string, number> }>({ files: 0, was: {} })
  let toGet = $state(0)
  let error = $state<string | null>(null)
  let proving = $state<Upgrade | null>(null)
  const shown = $state<Record<Level, number>>({ ready: PAGE, look: PAGE, no: PAGE })
  // What the user ticked or not: ready ones start ticked, the others don't. A tick given to a
  // ready one doesn't count any more when something speaks against it by now.
  const said = new SvelteMap<number, { on: boolean; level: Level }>()
  function ticked(u: Upgrade): boolean {
    const s = said.get(u.group_id)
    if (u.level === 'no' || (s && !s.on)) return false
    return u.level === 'ready' || s?.level === u.level
  }

  let ticket = 0
  async function load() {
    const mine = ++ticket
    try {
      const [page, wanted] = await Promise.all([
        api.get<{ items: Upgrade[]; done: typeof done }>('/api/upgrades'),
        api.get<WantedCopy[]>('/api/upgrades/wanted'),
      ])
      if (mine !== ticket) return
      items = page.items
      done = page.done
      toGet = wanted.length
      error = null
    } catch (e) {
      if (mine === ticket) error = errorText(e)
    }
  }
  void load()
  $effect(() => whenJobFinishes((j) => { if (['find_duplicates', 'find_issues', 'analyze', 'apply_actions', 'undo_actions'].includes(j.kind)) void load() }))

  const of = (level: Level) => items?.filter((u) => u.level === level) ?? []
  const chosen = $derived(items?.filter(ticked) ?? [])
  const wasText = $derived(
    Object.entries(done.was).filter(([k]) => PROBLEMS[k]).map(([k, n]) => `${f.count(n)} ${PROBLEMS[k][0]}`).join(', '),
  )

  function flip(u: Upgrade) {
    said.set(u.group_id, { on: !ticked(u), level: u.level })
  }
  function all(level: Level, on: boolean) {
    for (const u of of(level)) if (ticked(u) !== on) flip(u)
  }
  const swap = (list: Upgrade[]) => planUpgrades(list.map((u) => u.group_id), () => void load())

  /** The other copy goes on where this one is, so the ear can compare. */
  function hear(u: Upgrade, t: UpgradeFile) {
    const same = [u.new, ...u.old].some((x) => x.id === player.track?.id && x.id !== t.id)
    play(t, same ? { startAt: Math.min(currentTime(), Math.max(0, (t.duration_s ?? 0) - 5)) } : {})
  }
  const name = (u: Upgrade) => u.old[0].title ?? u.new.title ?? u.old[0].filename
  const format = (t: UpgradeFile) => `${(t.ext ?? '?').toUpperCase()}${!t.is_lossless && t.bitrate_kbps ? ` ${f.bitrate(t)}` : ''}`
  const sound = (t: UpgradeFile) => {
    const bad = t.problems.map((p) => PROBLEMS[p]?.[1]).filter((p) => p && p !== 'low bitrate')
    if (t.quality_verdict === 'fake_lossless') return 'made from an MP3'
    if (bad.length) return bad.join(', ')
    return t.cutoff_hz ? `up to ${(t.cutoff_hz / 1000).toFixed(1)} kHz` : ''
  }
</script>

{#snippet file(u: Upgrade, t: UpgradeFile, better: boolean)}
  {@const on = player.track?.id === t.id && player.playing}
  <button class={['file', { better, on }]} onclick={() => hear(u, t)} title={t.path} aria-label="{on ? 'Pause' : 'Listen to'} the {better ? 'new' : 'old'} copy of {name(u)}: {format(t)} {sound(t)}">
    <PlayIcon playing={on} size={16} />
    <span><b>{format(t)}</b>{' '}<span class="clip">{sound(t)}</span></span>
  </button>
{/snippet}

{#snippet row(u: Upgrade)}
  <li class={{ no: u.level === 'no' }}>
    {#if u.level !== 'no'}
      <label class="tick"><input type="checkbox" checked={ticked(u)} onchange={() => flip(u)} aria-label="Swap {name(u)}" /></label>
    {/if}
    <Artwork trackId={u.old[0].id} size={44} seed={u.old[0].artist ?? u.old[0].filename} radius="var(--radius-sm)" />
    <span class="who">
      <b class="clip">{name(u)}{#if u.old[0].mix}{' '}<i>{u.old[0].mix}</i>{/if}</b>
      <span class="clip">{u.old[0].artist ?? u.new.artist ?? 'Unknown artist'}</span>
    </span>
    <span class="swap">
      <span class="olds">{#each u.old as t (t.id)}{@render file(u, t, false)}{/each}</span>
      <ArrowRight size={18} aria-hidden="true" />
      {@render file(u, u.new, u.level !== 'no')}
    </span>
    <span class="why">
      {#if u.level === 'ready'}{u.gains.join(', ').replace(/^./, (c) => c.toUpperCase())}
      {:else}{u.against.join(' ')}{/if}
    </span>
    <span class="more">
      <button class="icon" title="Hear the difference" aria-label="Hear the difference: {name(u)}" onclick={() => (proving = u)}><AudioLines size={17} /></button>
      <a class="button icon" href={href('library', { track: u.new.id })} title="Show the new file in the library" aria-label="Show the new file of {name(u)} in the library"><PanelRightOpen size={17} /></a>
    </span>
  </li>
{/snippet}

<div class="page">
  <PageHeader title="Upgrades" subtitle="Better copies of songs you have. Playlists, cues and your edits move to the new file; the old one goes to quarantine.">
    {#if toGet || items?.length}<a class="button" href={href('shopping', { from: 'upgrades' })}><ShoppingBag size={16} /> Shopping list{#if toGet}{' '}<span class="num">{f.count(toGet)}</span>{/if}</a>{/if}
    {#if items?.some((u) => u.level !== 'no')}
      <button class="primary big" disabled={!chosen.length} onclick={() => swap(chosen)}><CircleArrowUp size={18} /> {chosen.length ? `Swap ${f.plural(chosen.length, 'song')}…` : 'Tick what to swap'}</button>
    {/if}
  </PageHeader>

  {#if done.files}
    <p class="done"><Sparkles size={18} /> <span><strong>{f.plural(done.files, 'file')}</strong> replaced by a better copy so far{wasText ? `: ${wasText}` : ''}.</span> <a href="#/history">History</a></p>
  {/if}

  {#if error || !items}
    <Loading {error} onretry={load} rows={6} />
  {:else if !items.length}
    <EmptyState
      icon={CircleArrowUp}
      title={done.files ? 'Everything is swapped' : 'No better copies yet'}
      text="Download a better version of a song into one of your music folders, then scan and analyze. It shows up here next to the old file, ready to swap."
    >
      <a class="button primary big" href={href('issues', { kind: 'low_bitrate' })}>Songs in poor quality <ArrowRight size={18} /></a>
      {#if toGet}<a class="button big" href={href('shopping', { from: 'upgrades' })}>Shopping list</a>{/if}
    </EmptyState>
  {:else}
    {#each GROUPS as g (g.level)}
      {@const list = of(g.level)}
      {#if list.length}
        {@const n = list.filter(ticked).length}
        <section aria-label={g.title}>
          <header>
            <div>
              <h2>{g.title} <span class="num">{f.count(list.length)}</span></h2>
              <p>{g.text}</p>
            </div>
            {#if g.level !== 'no' && list.length > 1}
              <label class="tick all"><input type="checkbox" checked={n === list.length} indeterminate={n > 0 && n < list.length} onchange={() => all(g.level, n < list.length)} /> All {f.count(list.length)}</label>
            {/if}
          </header>
          <ul>{#each list.slice(0, shown[g.level]) as u (u.group_id)}{@render row(u)}{/each}</ul>
          {#if list.length > shown[g.level]}
            <button onclick={() => (shown[g.level] += PAGE)}>Show more ({f.count(list.length - shown[g.level])} left)</button>
          {/if}
        </section>
      {/if}
    {/each}
    {#if of('look').some((u) => u.against.some((a) => a.includes('version names') || a.includes('sound isn')))}
      <p class="muted">Not the same song after all? Say so under <a href="#/duplicates">Duplicates <ExternalLink size={14} /></a>, and it disappears here too.</p>
    {/if}
  {/if}
</div>

{#if proving}
  {@const u = proving}
  <Dialog title="Hear the difference" width="40rem" onclose={() => (proving = null)}>
    <Proof copies={[u.new, ...u.old].map((t) => ({ id: t.id, name: `${t.id === u.new.id ? 'New' : 'Old'}: ${format(t)}, ${t.filename}` }))} />
    {#snippet buttons()}
      <button onclick={() => (proving = null)}>Close</button>
      {#if u.level !== 'no'}<button class="primary" onclick={() => ((proving = null), swap([u]))}>Swap this one…</button>{/if}
    {/snippet}
  </Dialog>
{/if}

<style>
  p {
    margin: 0;
  }
  .done {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    margin-bottom: var(--s-6);
  }
  .done > :global(svg) {
    color: var(--accent);
  }
  section {
    margin-bottom: var(--s-8);
  }
  section header {
    display: flex;
    align-items: flex-end;
    justify-content: space-between;
    gap: var(--s-5);
    margin-bottom: var(--s-4);
  }
  h2 {
    margin: 0;
  }
  h2 .num {
    margin-left: var(--s-2);
    font-weight: 400;
    color: var(--muted);
  }
  header p,
  .who > span,
  .why {
    color: var(--muted);
  }
  ul {
    margin: 0 0 var(--s-4);
    padding: 0;
    list-style: none;
  }
  li {
    display: grid;
    grid-template-columns: auto 44px minmax(120px, 1.1fr) minmax(320px, 1.5fr) minmax(120px, 1fr) auto;
    align-items: center;
    gap: var(--s-5);
    padding: var(--s-4);
    border-radius: var(--radius);
    content-visibility: auto;
    contain-intrinsic-height: auto 68px;
  }
  li.no {
    grid-template-columns: 44px minmax(120px, 1.1fr) minmax(320px, 1.5fr) minmax(120px, 1fr) auto;
  }
  li:hover {
    background: var(--surface-2);
  }
  .tick {
    display: flex;
    align-items: center;
    gap: var(--s-3);
    min-height: var(--control);
    padding: 0 var(--s-3);
    cursor: pointer;
  }
  .who {
    display: grid;
    min-width: 0;
  }
  .who i {
    font-style: normal;
    font-weight: 400;
    color: var(--muted);
  }
  .clip {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .swap {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
    align-items: center;
    gap: var(--s-3);
  }
  .swap > :global(svg) {
    color: var(--muted);
  }
  .olds {
    display: grid;
    gap: var(--s-2);
  }
  .file {
    display: flex;
    justify-content: flex-start;
    gap: var(--s-4);
    width: 100%;
    height: auto;
    min-width: 0;
    padding: var(--s-3) var(--s-4);
    text-align: left;
  }
  .file > span {
    display: grid;
    min-width: 0;
    line-height: 1.3;
  }
  .file .clip {
    font-size: var(--t-2);
    font-weight: 400;
    color: var(--muted);
  }
  .file.better {
    border-color: var(--accent);
  }
  .file.on {
    background: var(--accent-row);
  }
  .more {
    display: flex;
    gap: var(--s-2);
  }
  @media (max-width: 1240px) {
    li,
    li.no {
      grid-template-columns: auto 44px minmax(0, 1fr) auto;
    }
    li.no {
      grid-template-columns: 44px minmax(0, 1fr) auto;
    }
    .more {
      grid-row: 1;
      grid-column: -2;
    }
    .swap,
    .why {
      grid-column: 1 / -1;
    }
  }
</style>
