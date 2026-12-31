<script lang="ts">
  // The end of "Wander" (D-141): every song that felt off leads to the game that finds out why. What fits can stay for good.
  import { onMount } from 'svelte'
  import { Check } from '@lucide/svelte'
  import { api, errorText } from '../../lib/api'
  import { genreChange } from '../../lib/genres.svelte'
  import { player } from '../../lib/player.svelte'
  import { titleOf, type Doubt, type Game, type Moved, type Song, type WanderReport } from '../../lib/games'
  import Loading from '../Loading.svelte'
  import PlayCover from '../PlayCover.svelte'
  import SomethingOff from '../SomethingOff.svelte'

  let { game, hear, onsettled }: { game: Game; hear: (s: Song) => void; onsettled: (step: number, moved: Moved[]) => void } = $props()

  let report = $state.raw<WanderReport | null>(null)
  let error = $state<string | null>(null)
  let busy = $state(false)

  async function load() {
    error = null
    try {
      report = await api.get<WanderReport>(`/api/games/${game.id}/proposal`)
    } catch (e) {
      error = errorText(e)
    }
  }
  onMount(load)
  const open = $derived(report?.off.filter((d) => !d.moved).length ?? 0)

  async function settle(songs: number[]) {
    if (busy) return
    busy = true
    const r = await genreChange(() => api.post<{ step: number }>(`/api/games/${game.id}/keep`, { songs }))
    busy = false
    if (r) onsettled(r.step, [])
  }
</script>

{#if error}
  <Loading {error} onretry={load} />
{:else if !report}
  <Loading rows={5} />
{:else}
  <header>
    <h1>{report.off.length ? `${report.off.length} of ${report.answers} felt off` : 'Nothing felt off'}</h1>
    <p>{report.off.length ? open ? 'Find out by ear where they belong. You can come back here after each one.' : 'You have found a place for all of them.' : 'These were the songs Cratewise had the most doubts about.'}</p>
  </header>
  {#if report.often.length}
    <section class="often" aria-label="Perhaps it is the genre">
      <p>Perhaps it isn’t the songs but the genre:</p>
      {#each report.often as g (g.id)}<div><b>{g.name}</b><span class="muted">{g.songs} songs felt off</span><SomethingOff ask={g.name} genres={[g]} /></div>{/each}
    </section>
  {/if}
  <div class={{ lists: report.off.length && report.fits.length }}>
    {#if report.off.length}{@render list('Felt off', report.off, true)}{/if}
    {#if report.fits.length}{@render list('Fit where they are', report.fits, false)}{/if}
  </div>
  <div class="decide">
    {#if report.fits.length}
      <button class={['big', { primary: !open }]} disabled={busy} onclick={() => settle(report!.fits.map((x) => x.song.id))}>{report.fits.length === 1 ? 'Finish and keep the one that fits' : `Finish and keep the ${report.fits.length} that fit`}</button>
      <button class="big ghost" disabled={busy} onclick={() => settle([])}>Just finish</button>
      <span class="muted">Kept songs stay in their genre and aren’t doubted again.</span>
    {:else}<button class={['big', { primary: !open }]} disabled={busy} onclick={() => settle([])}>Finish</button>{/if}
  </div>
{/if}

{#snippet list(title: string, some: Doubt[], off: boolean)}
  <section aria-label={title}>
    <h2>{title} <span class="num muted">{some.length}</span></h2>
    <ul>
      {#each some as d, i (d.song.id)}
        <li>
          <PlayCover trackId={d.song.id} seed={d.song.artist} size={48} always name={titleOf(d.song)} on={player.track?.id === d.song.id && player.playing} onclick={() => hear(d.song)} />
          <div class="who"><b title={titleOf(d.song)}>{titleOf(d.song)}</b><span>{d.song.artist ?? 'Unknown artist'}</span><span class="muted small">{#if d.moved}Now in {d.moved.join(' and ') || 'no genre'}{:else}In {d.genre.name}{off && d.close.length ? `. Sounds like ${d.close.slice(0, 2).map((g) => g.name).join(' or ')}` : ''}{/if}</span></div>
          {#if d.moved}<span class="sorted"><Check size={16} /> Sorted out</span>{:else if off}<SomethingOff ask={titleOf(d.song)} main={i === 0} song={d.song.id} genres={[d.genre]} />{/if}
        </li>
      {/each}
    </ul>
  </section>
{/snippet}

<style>
  h1 {
    margin: 0;
    font-size: var(--t-6);
  }
  h2 {
    margin: 0;
    font-size: var(--t-4);
  }
  p {
    margin: var(--s-3) 0 0;
  }
  .small {
    font-size: var(--t-2);
  }
  .sorted {
    display: flex;
    align-items: center;
    gap: var(--s-3);
    color: var(--ok);
  }
  .often div {
    display: flex;
    align-items: center;
    gap: var(--s-5);
    min-height: var(--control);
  }
  .often span {
    flex: 1;
  }
  .often {
    padding: var(--s-5) var(--s-6);
    border-radius: var(--radius-lg);
    background: var(--surface);
  }
  .often p {
    margin: 0;
  }
  .lists {
    display: grid;
    grid-template-columns: 3fr 2fr;
    align-items: start;
    gap: var(--s-7);
  }
  ul {
    margin: var(--s-3) 0 0;
    padding: 0;
    list-style: none;
  }
  li {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    padding: var(--s-3) 0;
    border-top: 1px solid var(--border);
  }
  .who {
    flex: 1;
    display: grid;
    min-width: 0;
  }
  .who > * {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .decide {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: var(--s-4);
  }
</style>
