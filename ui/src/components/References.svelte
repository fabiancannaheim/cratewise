<script lang="ts">
  // An own track against references (S3): choose on the left, hear and read what differs on the right.
  import { onDestroy } from 'svelte'
  import { AudioWaveform, Copy, ListTree, Pause, Play, Plus, Square, X } from '@lucide/svelte'
  import * as f from '../lib/format'
  import { addRef, asText, compare, dropRef, hear, hearFrom, keyOf, MOST, num, RANGE, sentences, setMine, studio, type Beside, type Song, type Whole } from '../lib/reference.svelte'
  import { ear, PIECE_S, stop } from '../lib/together.svelte'
  import { errorText, saveFrom } from '../lib/api'
  import { toast } from '../lib/toast.svelte'
  import EmptyState from './EmptyState.svelte'
  import Loading from './Loading.svelte'
  import SongPicker from './SongPicker.svelte'
  import StudioHead from './StudioHead.svelte'
  import ArrangementMap from './charts/ArrangementMap.svelte'
  import ChartCard from './charts/ChartCard.svelte'
  import CurveSpan from './charts/CurveSpan.svelte'

  let picking = $state<'mine' | 'ref' | 'template' | null>(null)
  let making = $state(false)
  onDestroy(stop)

  const r = $derived(studio.result)
  const songs = $derived(studio.mine ? [studio.mine, ...studio.refs] : [])
  const one = $derived(studio.refs.length === 1)
  const said = $derived(r ? sentences(r, one ? 'your reference' : 'any of your references') : [])

  const WHOLE: { id: Whole; name: string; what: string; unit: string }[] = [
    { id: 'lufs', name: 'Loudness', what: 'over the whole track', unit: 'LUFS' },
    { id: 'loudest', name: 'Loudest moment', what: '3 seconds', unit: 'LUFS' },
    { id: 'peak_db', name: 'True peak', what: 'above 0 it can distort', unit: 'dB' },
    { id: 'punch', name: 'Punch', what: 'how far peaks stand out', unit: 'dB' },
    { id: 'range_lu', name: 'Quiet to loud', what: 'between the parts', unit: 'LU' },
  ]
  const span = (b: Beside, digits = num) => (b.low === b.high ? digits(b.low) : `${digits(b.low)} to ${digits(b.high)}`)
  const whole = (n: number) => String(Math.round(n))
  const rows = $derived(r ? r.hz.map((h, i) => [h, r.mine.curve[i], r.low[i], r.high[i]]) : [])

  const built = $derived(songs.map((s, i) => ({ name: i ? s.title : 'My track', built: studio.built[i]?.built ?? null, error: studio.built[i]?.error })))
  const known = $derived(built.some((b) => b.built?.parts.length))
  const kicks = $derived(built.some((b) => b.built?.kick))
  async function copy() {
    try {
      await navigator.clipboard.writeText(asText(built))
      toast('Copied. Paste it into your notes.')
    } catch {
      toast("Couldn't copy to the clipboard.", { tone: 'error' })
    }
  }

  async function template(s: Song) {
    making = true
    try {
      await saveFrom('/api/reference/live-set', s.source)
      toast(`Saved to your Downloads folder: an empty Live set with the structure of ${s.title}.`, { timeout: 12000 })
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
    making = false
  }

  function pick(s: Song) {
    if (picking === 'template') void template(s)
    else if (picking === 'mine') setMine(s)
    else addRef(s)
    picking = null
  }
  /** Keys 1 to 6 switch while listening. */
  function keydown(e: KeyboardEvent) {
    const n = Number(e.key)
    if (picking || !r || e.ctrlKey || e.metaKey || e.altKey || (e.target as HTMLElement).closest('input, textarea') || !(n >= 1 && n <= songs.length)) return
    e.preventDefault()
    void hear(n - 1)
  }
</script>

<svelte:window onkeydown={keydown} />

{#snippet entry(s: Song, drop: () => void)}
  <div class="entry">
    <span class="what"><b>{s.title}</b>{#if s.artist}<span class="muted">{s.artist}</span>{/if}</span>
    <button class="icon ghost" title="Take out" aria-label="Take out {s.title}" onclick={drop}><X size={17} /></button>
  </div>
{/snippet}
{#snippet outside(b: Beside, unit: string)}
  {#if b.off}<span class="tone-warn">{num(Math.abs(b.off))} {unit} {b.off > 0 ? 'above' : 'below'}</span>{:else}<span class="muted">alike</span>{/if}
{/snippet}

<div class="studio">
  <div class="choose">
    <StudioHead />
    <p class="muted">For music you make yourself: does your track sound as good as the songs you like?</p>
    <section aria-label="My track">
      <h2>My track</h2>
      {#if studio.mine}{@render entry(studio.mine, () => setMine(null))}
      {:else}<button class="primary" onclick={() => (picking = 'mine')}><Plus size={16} /> Choose my track…</button>{/if}
    </section>
    <section aria-label="References">
      <h2>References</h2>
      {#each studio.refs as s (keyOf(s))}{@render entry(s, () => dropRef(s))}{/each}
      {#if studio.refs.length < MOST}<button class={{ primary: studio.mine && !studio.refs.length }} onclick={() => (picking = 'ref')}><Plus size={16} /> Add a reference…</button>{/if}
    </section>
    <section aria-label="Start a new track">
      <h2>Start a new track</h2>
      <p class="muted small">Build it like a song you love: an empty Ableton Live set with that song's tempo and a marker at each part.</p>
      <button disabled={making} onclick={() => (picking = 'template')}><ListTree size={16} /> {making ? 'Listening to the song…' : 'Structure of a song…'}</button>
    </section>
    <p class="muted small">Your files are only read. Cratewise says what differs, not what is right: that's for your ears.</p>
  </div>

  <div class="result" aria-busy={studio.busy}>
    {#if studio.error}
      <Loading error={studio.error} onretry={() => void compare()} />
    {:else if studio.busy}
      <div class="wait" role="status">
        <h2>Listening to song {Math.min(studio.done + 1, songs.length)} of {songs.length}</h2>
        <progress max={songs.length} value={studio.done} aria-label="Songs measured"></progress>
        <p class="muted">A few seconds per song, only the first time.</p>
      </div>
    {:else if !r}
      <EmptyState icon={AudioWaveform} title={studio.mine ? 'Now add a reference' : 'For the music you make yourself'} text={studio.mine ? 'A finished song whose sound you like. Up to five.' : 'You exported a track from Ableton and wonder why it sounds thinner than a song you love? Choose your track, then that song. You hear them in turn, equally loud, and read what differs, for example “3 dB less bass”. For DJing you don’t need this page.'} />
    {:else}
      <section class="listen" aria-label="Listen">
        <button class="icon primary go" title={ear.playing ? 'Stop' : 'Play'} aria-label={ear.playing ? 'Stop' : 'Play'} disabled={ear.loading} onclick={() => (ear.playing ? stop() : hear(ear.heard))}>
          {#if ear.playing}<Pause size={20} />{:else}<Play size={20} />{/if}
        </button>
        <div class="who" role="group" aria-label="Which song you hear">
          {#each songs as s, i (keyOf(s))}
            <button aria-pressed={ear.heard === i} title={s.title} onclick={() => hear(i)}><kbd>{i + 1}</kbd><span class="clip">{i ? s.title : 'My track'}</span></button>
          {/each}
        </div>
        <p class="muted small">The loudest {PIECE_S} seconds of each, at the same loudness. Switch while it plays.</p>
        {#if ear.error}<p class="tone-bad" role="alert">{ear.error}</p>{/if}
      </section>

      <section aria-label="What differs">
        <h2>What differs</h2>
        {#if said.length}<ul class="said">{#each said as text (text)}<li>{text}</li>{/each}</ul>
        {:else}<p>Nothing stands out: your track is within the span of {one ? 'your reference, give or take a little' : 'your references'}.</p>{/if}
        {#if r.whole.peak_db.mine > 0}<p class="muted">Your track peaks at {num(r.whole.peak_db.mine)} dB. Above 0 it can distort on some players.</p>{/if}
        {#if r.mine.capped || r.refs.some((x) => x.capped)}<p class="muted">Of songs longer than 10 minutes, only the first 10 are compared.</p>{/if}
      </section>

      <ChartCard title="Balance" subtitle="Level of each frequency in dB, as if all songs were equally loud" head={['Hz', 'My track', 'Lowest reference', 'Highest reference']} {rows}>
        <div class="legend"><span><i class="mine"></i> My track</span><span><i class={['span', { one }]}></i> {one ? 'Your reference' : `Span of your ${studio.refs.length} references`}</span></div>
        <CurveSpan hz={r.hz} mine={r.mine.curve} low={r.low} high={r.high} {one} label="Balance of the frequencies" />
      </ChartCard>

      <section aria-label="Arrangement">
        <header>
          <div><h2>Arrangement</h2><p class="muted small">In bars, so songs of different tempo line up. Click a part to hear it.</p></div>
          {#if ear.from !== null}<button onclick={stop}><Square size={15} /> Stop {ear.from ? songs[ear.from]?.title : 'my track'}</button>{/if}
          <button disabled={!known} onclick={copy}><Copy size={16} /> Copy as text</button>
        </header>
        <ArrangementMap songs={built} onplay={(n, ms) => void hearFrom(n, ms)} />
        {#if known}<p class="muted small">Parts are found by listening for changes, so take their names as a hint.</p>{/if}
      </section>

      <div class="tables">
        {#if kicks}
          <table class="plain" aria-label="Kick">
            <thead><tr><th>Kick</th><th>Tone</th><th class="n">Length</th></tr></thead>
            <tbody>
              {#each built as b, i (i)}
                <tr><th scope="row">{b.name}</th>
                  {#if b.built?.kick}<td>around {f.note(b.built.kick.hz)} <span class="muted num">{num(b.built.kick.hz)} Hz</span></td><td class="n">{whole(b.built.kick.ms)} <span class="muted">ms</span></td>
                  {:else}<td colspan="2" class="muted">{b.built || b.error ? 'not clear enough to tell' : 'listening…'}</td>{/if}
                </tr>
              {/each}
            </tbody>
          </table>
        {/if}
        <table class="plain" aria-label="Loudness">
          <thead><tr><th>Loudness</th><th class="n">My track</th><th class="n">{one ? 'Reference' : 'References'}</th><th>Difference</th></tr></thead>
          <tbody>
            {#each WHOLE as w (w.id)}
              <tr><th scope="row">{w.name}<span class="muted small">{w.what}</span></th><td class="n">{num(r.whole[w.id].mine)} <span class="muted">{w.unit}</span></td><td class="n">{span(r.whole[w.id])}</td><td>{@render outside(r.whole[w.id], w.unit === 'LU' ? 'LU' : 'dB')}</td></tr>
            {/each}
          </tbody>
        </table>
        <table class="plain" aria-label="Width">
          <thead><tr><th>Width, share at the sides</th><th class="n">My track</th><th class="n">{one ? 'Reference' : 'References'}</th><th>Difference</th></tr></thead>
          <tbody>
            {#each r.ranges as x (x.name)}
              <tr><th scope="row">{RANGE[x.name].name}<span class="muted small">{RANGE[x.name].hz}</span></th><td class="n">{whole(x.width.mine)} %</td><td class="n">{span(x.width, whole)} %</td><td>{#if x.width.off}<span class="tone-warn">{x.width.off > 0 ? 'wider' : 'narrower'}</span>{:else}<span class="muted">alike</span>{/if}</td></tr>
            {/each}
          </tbody>
        </table>
      </div>
      <p class="muted small">Length: {f.duration(r.mine.seconds)}, {one ? 'reference' : 'references'} {r.refs.map((x) => f.duration(x.seconds)).join(', ')}</p>
    {/if}
  </div>
</div>
{#if picking}<SongPicker title={picking === 'template' ? 'Whose structure?' : picking === 'mine' ? 'Choose my track' : 'Add a reference'} start={picking === 'mine' ? 'file' : 'library'} onpick={pick} onclose={() => (picking = null)} />{/if}

<style>
  .studio {
    height: 100%;
    display: grid;
    grid-template-columns: minmax(17rem, 21rem) minmax(0, 1fr);
  }
  .choose {
    display: flex;
    flex-direction: column;
    gap: var(--s-6);
    padding: var(--s-7);
    background: var(--surface);
    overflow: auto;
  }
  .choose > * {
    flex-shrink: 0;
    margin: 0;
  }
  .choose section {
    display: grid;
    justify-items: start;
    gap: var(--s-4);
  }
  h2 {
    margin: 0;
    font-size: var(--t-4);
  }
  .entry {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    width: 100%;
    padding: var(--s-4) var(--s-4) var(--s-4) var(--s-5);
    border-radius: var(--radius);
    background: var(--surface-3);
  }
  .what {
    display: grid;
    flex: 1;
    min-width: 0;
    overflow-wrap: anywhere;
  }
  .result {
    display: flex;
    flex-direction: column;
    gap: var(--s-7);
    padding: var(--s-7);
    overflow: auto;
  }
  .result > :global(*) {
    flex-shrink: 0;
  }
  .wait {
    display: grid;
    gap: var(--s-5);
    max-width: 26rem;
    margin: var(--s-9) auto;
    width: 100%;
  }
  .wait p,
  .listen p {
    margin: 0;
  }
  progress {
    width: 100%;
  }
  .listen {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr);
    align-items: center;
    gap: var(--s-4) var(--s-5);
  }
  .listen .go {
    background: var(--accent);
    color: var(--accent-text);
    width: var(--control-l);
    height: var(--control-l);
    border-radius: var(--r-full);
  }
  .who {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-3);
  }
  .who button {
    max-width: 16rem;
  }
  .who button[aria-pressed='true'] {
    background: var(--accent-soft);
    border-color: var(--accent);
  }
  .listen p {
    grid-column: 2;
  }
  .said {
    display: grid;
    gap: var(--s-3);
    margin: var(--s-4) 0 0;
    padding-left: var(--s-6);
  }
  .legend {
    display: flex;
    gap: var(--s-6);
    font-size: var(--t-2);
    color: var(--muted);
  }
  .legend span {
    display: inline-flex;
    align-items: center;
    gap: var(--s-3);
  }
  i {
    width: 16px;
    height: 2px;
    background: var(--accent);
  }
  i.span {
    height: 10px;
    border-radius: var(--radius-sm);
    background: var(--series-other);
  }
  i.one {
    height: 2px;
    background: var(--muted);
  }
  header {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    margin-bottom: var(--s-5);
  }
  header div {
    flex: 1;
    min-width: 0;
  }
  header p {
    margin: var(--s-1) 0 0;
  }
  .tables {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(26rem, 1fr));
    gap: var(--s-7);
    align-items: start;
  }
  tbody th {
    color: var(--text);
    font-size: var(--t-3);
    font-weight: 400;
    text-align: left;
  }
  tbody th span {
    display: block;
  }
  .n {
    text-align: right;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }
</style>
