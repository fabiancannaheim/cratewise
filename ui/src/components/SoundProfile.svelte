<script lang="ts" module>
  export type Heard = {
    values: Record<string, { value: number; rank: number }>
    styles: [string, number][]
    themes: [string, number][]
  }
  export type Trait = { key: string; name: string; low: string; high: string; rank: number }
</script>

<script lang="ts">
  // How a song feels and sounds (M13, D-096): where it stands in the user's library between two
  // opposites, and the styles it sounds like. The place in the library says more than the raw
  // numbers. The most unusual things come first: they are what makes this song special.
  let { heard, traits }: { heard: Heard | null; traits: Trait[] } = $props()

  const FEW = 5
  let all = $state(false)
  const sorted = $derived(traits.toSorted((a, b) => Math.abs(b.rank - 0.5) - Math.abs(a.rank - 0.5)))
  const shown = $derived(all ? traits : sorted.slice(0, FEW))
  const more = (t: Trait) => `${t.name}: more than ${Math.round(t.rank * 100)} % of your songs`
</script>

<h3>How it sounds <small>compared with your library</small></h3>
<ul>
  {#each shown as t (t.key)}
    <li title={more(t)}>
      <span class={{ on: t.rank < 0.5 }}>{t.low}</span>
      <div class="line" role="img" aria-label={more(t)}><i style:left="{Math.min(t.rank, 0.5) * 100}%" style:width="{Math.max(0.02, Math.abs(t.rank - 0.5)) * 100}%"></i></div>
      <span class={{ on: t.rank > 0.5 }}>{t.high}</span>
    </li>
  {/each}
</ul>
{#if traits.length > FEW}<button class="small ghost" aria-expanded={all} onclick={() => (all = !all)}>{all ? 'Only what stands out' : `Show all ${traits.length}`}</button>{/if}
{#if heard?.styles.length}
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
    grid-template-columns: minmax(0, 7.5rem) 1fr minmax(0, 7.5rem);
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
    margin: var(--s-4) 0 var(--s-5);
    color: var(--muted);
  }
  strong {
    color: var(--text);
  }
</style>
