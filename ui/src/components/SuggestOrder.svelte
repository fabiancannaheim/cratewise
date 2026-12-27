<script lang="ts">
  // Suggest an order for an own playlist (M32): pick how the energy should run, see the result
  // beside the order of now, take it over or not. Nothing is saved before "Use this order".
  import { api, errorText, type OrderQuality, type PlaylistDetail, type SuggestedOrder } from '../lib/api'
  import * as f from '../lib/format'
  import { keysMix } from '../lib/keys'
  import Dialog from './Dialog.svelte'
  import KeyChip from './KeyChip.svelte'
  import Transitions from './Transitions.svelte'
  import SetFlow, { flowOf } from './charts/SetFlow.svelte'

  let { detail, onuse, onclose }: { detail: PlaylistDetail; onuse: (positions: number[]) => void; onclose: () => void } = $props()

  const SHAPES = [
    { id: 'smooth', name: 'Smooth', what: 'Best transitions, no matter where the energy goes' },
    { id: 'build', name: 'Rise', what: 'From calm to intense' },
    { id: 'peak', name: 'Peak', what: 'Up to a peak, then down again: a whole set' },
    { id: 'wind', name: 'Wind down', what: 'From intense to calm' },
  ] as const

  let shape = $state<(typeof SHAPES)[number]['id']>('peak')
  let first = $state(false)
  let last = $state(false)
  let result = $state<SuggestedOrder | null>(null)
  let error = $state<string | null>(null)
  let busy = $state(true)

  let turn = 0
  $effect(() => {
    const body = { shape, keep_first: first, keep_last: last }
    const mine = ++turn
    busy = true
    api.post<SuggestedOrder>(`/api/playlists/${detail.id}/suggest-order`, body).then(
      (r) => mine === turn && ((result = r), (error = null), (busy = false)),
      (e) => mine === turn && ((result = null), (error = errorText(e)), (busy = false)),
    )
  })

  const items = $derived(result ? result.positions.map((p) => detail.items[p]) : [])
  const inLibrary = $derived(items.flatMap((it) => it.match.track ?? []))
  let hearing = $state(false)
  const same = $derived(!!result && result.positions.every((p, i) => p === i))
  const points = $derived(flowOf(items))
  const noEnergy = $derived(!detail.items.some((it) => it.match.track?.energy != null))
  const title = (n: number) => detail.items[n]?.title ?? ''

  const FACTS: { key: keyof OrderQuality; name: string; show: (v: number) => string }[] = [
    { key: 'key_clashes', name: 'Keys that clash', show: String },
    { key: 'tempo_jumps', name: 'Tempo jumps over 6 %', show: String },
    { key: 'artist_repeats', name: 'Same artist twice in a row', show: String },
    { key: 'energy_step', name: 'Energy step between songs', show: (v) => (v * 10).toFixed(1) },
  ]

  /** What stands out in the step from the track before. */
  function step(i: number): string {
    const [a, b] = [points[i - 1], points[i]]
    if (!a || !b) return ''
    const out: string[] = []
    if (a.bpm && b.bpm && Math.round(a.bpm) !== Math.round(b.bpm)) {
      const d = Math.round(b.bpm) - Math.round(a.bpm)
      out.push(`${d > 0 ? '+' : '−'}${Math.abs(d)} BPM`)
    }
    if (a.key && b.key) out.push(a.key === b.key ? 'same key' : keysMix(a.key, b.key) ? 'keys mix' : 'keys clash')
    return out.join(', ')
  }
</script>

<Dialog title="Suggest an order" width="46rem" {onclose}>
  <fieldset class="shapes">
    <legend class="muted">How should the energy run?</legend>
    {#each SHAPES as s (s.id)}
      <label class={{ on: shape === s.id }}>
        <input type="radio" name="shape" value={s.id} bind:group={shape} />
        <span><strong>{s.name}</strong><span class="muted small">{s.what}</span></span>
      </label>
    {/each}
  </fieldset>
  <div class="keep">
    <label><input type="checkbox" bind:checked={first} /> <span>Start with “{title(0)}”</span></label>
    <label><input type="checkbox" bind:checked={last} /> <span>End with “{title(detail.items.length - 1)}”</span></label>
  </div>

  {#if error}
    <p class="error" role="alert">{error}</p>
  {:else if result}
    <div class={{ stale: busy }} aria-busy={busy}>
      {#if noEnergy && shape !== 'smooth'}<p class="muted">These songs have no energy values yet, so only tempo, key and sound count. Analyze them in the Library first.</p>{/if}
      <table>
        <thead><tr><th scope="col">In this playlist</th><th scope="col" class="num">Now</th><th scope="col" class="num">Suggested</th></tr></thead>
        <tbody>
          {#each FACTS as x (x.key)}
            {@const [a, b] = [result.before[x.key], result.after[x.key]]}
            {#if a !== null && b !== null}
              <tr><th scope="row">{x.name}</th><td class="num">{x.show(a)}</td><td class={['num', { better: b < a }]}>{x.show(b)}</td></tr>
            {/if}
          {/each}
        </tbody>
      </table>
      <SetFlow {points} />
      <!-- svelte-ignore a11y_no_noninteractive_tabindex (it scrolls: the keyboard has to reach it) -->
      <ol aria-label="Suggested order" tabindex="0">
        {#each items as it, i (it.position)}
          {@const t = it.match.track}
          <li>
            <span class="num muted">{i + 1}</span>
            <span class="what">{it.title} <span class="muted">{it.artist ?? ''}</span></span>
            <span class={['small', step(i).includes('clash') ? 'tone-warn' : 'muted']}>{step(i)}</span>
            <span class="num">{t?.bpm ? f.bpm(t.bpm) : ''}</span>
            <span>{#if t?.key_camelot}<KeyChip code={t.key_camelot} />{/if}</span>
          </li>
        {/each}
      </ol>
    </div>
  {:else}
    <p class="muted wait" role="status">Trying out orders…</p>
  {/if}

  {#snippet buttons()}
    {#if same && !busy}<span class="muted note">This is the order you have already.</span>{/if}
    <button disabled={busy || inLibrary.length < 2} onclick={() => (hearing = true)}>Hear the transitions</button>
    <button onclick={onclose}>Cancel</button>
    <button class="primary" disabled={busy || !result || same} onclick={() => onuse(result!.positions)}>Use this order</button>
  {/snippet}
</Dialog>
{#if hearing}<Transitions songs={inLibrary} onclose={() => (hearing = false)} />{/if}

<style>
  .shapes {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--s-4);
    margin: 0;
    padding: 0;
    border: 0;
  }
  legend {
    padding: 0;
    margin-bottom: var(--s-3);
  }
  .shapes label {
    display: flex;
    gap: var(--s-4);
    align-items: flex-start;
    padding: var(--s-4) var(--s-5);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    cursor: pointer;
  }
  .shapes label.on {
    border-color: var(--accent);
    background: var(--accent-row);
  }
  .shapes label > span {
    display: grid;
  }
  .keep {
    display: grid;
    gap: var(--s-2);
    margin: var(--s-5) 0;
  }
  .keep label {
    display: flex;
    gap: var(--s-3);
    align-items: center;
    min-width: 0;
  }
  .keep span,
  .what {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .stale {
    opacity: 0.5;
  }
  .wait {
    min-height: 12rem;
  }
  table {
    width: 100%;
    margin-bottom: var(--s-5);
    border-collapse: collapse;
  }
  th,
  td {
    padding: var(--s-2) 0;
    font-weight: 400;
    text-align: left;
    border-bottom: 1px solid var(--border);
  }
  thead th {
    color: var(--muted);
  }
  .num {
    text-align: right;
    font-variant-numeric: tabular-nums;
  }
  .better {
    font-weight: 600;
    color: var(--ok);
  }
  ol {
    max-height: 16rem;
    margin: var(--s-5) 0 0;
    padding: 0;
    overflow: auto;
    list-style: none;
  }
  li {
    display: grid;
    grid-template-columns: 28px minmax(0, 1fr) auto 48px 44px;
    gap: var(--s-4);
    align-items: center;
    min-height: 32px;
    border-bottom: 1px solid var(--border);
  }
  .note {
    margin-right: auto;
    align-self: center;
  }
</style>
