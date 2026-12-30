<script lang="ts">
  // Overview → "What got filled" (M24): per detail, what the files said themselves, what was
  // added since and by whom, and what is still missing.
  import { onMount } from 'svelte'
  import { inview } from '../lib/inview'
  import { api, errorText, type FilledRow } from '../lib/api'
  import { count } from '../lib/format'
  import { SOURCE_NAMES } from '../lib/genres.svelte'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { href } from '../lib/router.svelte'
  import { EDITED } from '../lib/values'

  let { here = false }: { /** On the page this links to. */ here?: boolean } = $props()
  let rows = $state<FilledRow[] | null>(null)
  let error = $state<string | null>(null)

  async function load() {
    try {
      rows = await api.get<FilledRow[]>('/api/stats/filled')
      error = null
    } catch (e) {
      error = errorText(e)
    }
  }
  onMount(() => {
    load()
    window.addEventListener(EDITED, load)
    const off = whenJobFinishes(load)
    return () => (off(), window.removeEventListener(EDITED, load))
  })

  const NAMES: Record<string, string> = { ...SOURCE_NAMES, filename: 'file name', user: 'you', copy: 'another copy', llm: 'AI web search' }
  const added = (r: FilledRow) => Object.values(r.filled).reduce((a, b) => a + b, 0)
  /** Never "100 %" while something is missing, never "0 %" when something is there. */
  function pct(n: number, total: number): string {
    if (!total) return '–'
    const p = (100 * n) / total
    return `${n === total ? 100 : Math.min(99, Math.max(n ? 1 : 0, Math.round(p)))} %`
  }
</script>

{#if error}
  <p class="error" role="alert">{error}</p>
{:else if rows?.[0]?.total}
  <section {@attach inview}>
    <header>
      <h2>What got filled</h2>
      <p>
        <span class="key file"></span> in your files <span class="key added"></span> added by Cratewise or you
        <span class="key none"></span> still missing
      </p>
      {#if !here}<a href={href('info')}>Fill more</a>{/if}
    </header>
    <table>
      <thead class="sr-only"><tr><th>Detail</th><th>Share</th><th>Now, and before</th><th>Added by</th><th>Missing</th></tr></thead>
      <tbody>
        {#each rows as r, i (r.field)}
          <tr>
            <th scope="row">{r.label}</th>
            <td class="share"><span class="bar in-side" style:--i={i * 5} aria-hidden="true"><i class="file" style:flex-grow={r.file}></i><i class="added" style:flex-grow={added(r)}></i><i class="none" style:flex-grow={r.missing}></i></span></td>
            <td class="now"><strong>{pct(r.file + added(r), r.total)}</strong>{#if added(r)}{' '}<span class="muted">was {pct(r.file, r.total)}</span>{/if}</td>
            <td class="muted">{Object.entries(r.filled).map(([s, n]) => `${count(n)} from ${NAMES[s] ?? s}`).join(', ')}</td>
            <td class="num">
              {#if r.missing}{count(r.missing)} missing{:else}<span class="muted">complete</span>{/if}{#if r.waiting}<span class="muted">{', '}<a href={href('review', r.field === 'genre' ? { kind: 'genre' } : { kind: 'detail', field: r.field })}>{count(r.waiting)} to review</a></span>{/if}
            </td>
          </tr>
        {/each}
      </tbody>
    </table>
    <p class="note">A genre like “Electronic” alone counts as missing. Everything added stays in Cratewise; your files aren't changed.</p>
  </section>
{/if}

<style>
  header {
    display: flex;
    align-items: baseline;
    flex-wrap: wrap;
    gap: var(--s-3) var(--s-6);
    margin-bottom: var(--s-5);
  }
  header a {
    margin-left: auto;
  }
  h2 {
    margin: 0;
    font-size: var(--t-4);
  }
  p {
    margin: 0;
    color: var(--muted);
  }
  table {
    width: 100%;
    border-collapse: collapse;
  }
  th,
  td {
    height: var(--control);
    padding: 0 var(--s-6) 0 0;
    text-align: left;
    white-space: nowrap;
  }
  tbody th {
    width: 1%;
    font-weight: 600;
  }
  .now strong {
    display: inline-block;
    min-width: 3.2em;
    font-weight: 600;
  }
  .num {
    text-align: right;
    font-variant-numeric: tabular-nums;
  }
  .share {
    width: 38%;
  }
  .bar {
    display: flex;
    height: 14px;
    gap: var(--s-1);
  }
  .bar i {
    flex-basis: 0;
    border-radius: var(--s-1);
  }
  .key {
    display: inline-block;
    width: 10px;
    height: 10px;
    margin-left: var(--s-4);
    border-radius: var(--s-1);
  }
  .key:first-child {
    margin-left: 0;
  }
  .file {
    background: var(--series-other);
  }
  .added {
    background: var(--accent);
  }
  .none {
    background: var(--surface-3);
  }
  .note {
    margin-top: var(--s-4);
    font-size: var(--t-2);
  }
</style>
