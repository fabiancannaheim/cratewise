<script lang="ts" module>
  export type Heard = {
    values: Record<string, { value: number; rank: number }>
    styles: [string, number][]
    themes: [string, number][]
  }
</script>

<script lang="ts">
  // What the sound models heard in one track (M13): where it stands in the user's library
  // between two opposites, how much voice there is, and the styles it sounds like. The
  // place in the library says more than the raw numbers.
  let { heard }: { heard: Heard } = $props()

  const SCALES = [
    { id: 'arousal', low: 'calm', high: 'intense' },
    { id: 'valence', low: 'dark', high: 'bright' },
    { id: 'mood_aggressive', low: 'gentle', high: 'aggressive' },
    { id: 'voice', low: 'instrumental', high: 'vocal' },
  ]
  const more = (rank: number, high: string) =>
    rank >= 0.5 ? `more ${high} than ${Math.round(rank * 100)} % of your tracks` : `less ${high} than ${Math.round((1 - rank) * 100)} % of your tracks`
</script>

<h3>How it sounds <small>compared with your library</small></h3>
<ul>
  {#each SCALES.filter((s) => heard.values[s.id]) as s (s.id)}
    {@const v = heard.values[s.id]}
    <li title={more(v.rank, s.high)}>
      <span class={{ on: v.rank < 0.5 }}>{s.low}</span>
      <div class="line" role="img" aria-label={more(v.rank, s.high)}><i style:left="{Math.min(v.rank, 0.5) * 100}%" style:width="{Math.max(0.02, Math.abs(v.rank - 0.5)) * 100}%"></i></div>
      <span class={{ on: v.rank > 0.5 }}>{s.high}</span>
    </li>
  {/each}
</ul>
{#if heard.styles.length}
  <p>Sounds like {#each heard.styles.slice(0, 3) as [name, sure], i (name)}{i ? ', ' : ''}<strong>{name}</strong> {Math.round(sure * 100)} %{/each}</p>
{/if}

<style>
  h3 {
    margin: 0 0 var(--s-4);
  }
  small {
    font-weight: 400;
    color: var(--faint);
  }
  ul {
    list-style: none;
    margin: 0 0 var(--s-5);
    padding: 0;
    display: grid;
    gap: var(--s-3);
  }
  li {
    display: grid;
    grid-template-columns: 84px 1fr 72px;
    align-items: center;
    gap: var(--s-4);
    color: var(--muted);
  }
  li > span:first-child {
    text-align: right;
  }
  .on {
    color: var(--text);
    font-weight: 600;
  }
  .line {
    position: relative;
    height: 6px;
    margin: 0 var(--s-3);
    border-radius: var(--radius-sm);
    background: var(--chart-rest);
  }
  i {
    position: absolute;
    height: 100%;
    border-radius: var(--radius-sm);
    background: var(--accent);
  }
  /* The middle: half of the library is on either side. */
  .line::after {
    content: '';
    position: absolute;
    left: 50%;
    top: -3px;
    bottom: -3px;
    width: 1px;
    background: var(--border-strong);
  }
  p {
    margin: 0 0 var(--s-5);
    color: var(--muted);
  }
  strong {
    color: var(--text);
  }
</style>
