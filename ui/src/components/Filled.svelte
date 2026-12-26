<script lang="ts">
  // Overview → "What got filled" (M24): per detail, what the files said themselves, what was
  // added since and by whom, and what is still missing.
  import { onMount } from 'svelte'
  import { api, errorText, type FilledRow } from '../lib/api'
  import { count } from '../lib/format'
  import { SOURCE_NAMES } from '../lib/genres.svelte'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { href } from '../lib/router.svelte'
  import { EDITED } from '../lib/values'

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
  <section>
    <header>
      <h2>What got filled</h2>
      <p>
        <span class="key file"></span> in your files <span class="key added"></span> added by Cratewise or you
        <span class="key none"></span> still missing
      </p>
      <a href={href('settings', { to: 'discogs' })}>Fill more with Discogs</a>
    </header>
    <table>
      <thead><tr><th>Detail</th><th class="num">Before</th><th class="num">Now</th><th><span class="sr-only">Share</span></th><th>Added by</th><th class="num">Missing</th></tr></thead>
      <tbody>
        {#each rows as r (r.field)}
          <tr>
            <th scope="row">{r.label}</th>
            <td class="num muted">{pct(r.file, r.total)}</td>
            <td class="num"><strong>{pct(r.file + added(r), r.total)}</strong></td>
            <td class="share"><span class="bar" aria-hidden="true"><i class="file" style:flex-grow={r.file}></i><i class="added" style:flex-grow={added(r)}></i><i class="none" style:flex-grow={r.missing}></i></span></td>
            <td class="muted">{Object.entries(r.filled).map(([s, n]) => `${NAMES[s] ?? s} ${count(n)}`).join(' · ') || '–'}</td>
            <td class="num">
              {count(r.missing)}{#if r.waiting}<span class="muted">{' · '}<a href={href('review', r.field === 'genre' ? { tab: 'genres' } : { tab: 'details', field: r.field })}>{count(r.waiting)} to review</a></span>{/if}
            </td>
          </tr>
        {/each}
      </tbody>
    </table>
    <p class="note">A genre like “Electronic” alone counts as missing. Everything added stays in Cratewise; your files aren't changed.</p>
  </section>
{/if}

<style>
  section {
    padding: var(--s-6) 0;
    border-top: 1px solid var(--border);
  }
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
    font-size: var(--t-5);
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
    padding: var(--s-3) var(--s-4) var(--s-3) 0;
    text-align: left;
    white-space: nowrap;
  }
  thead th {
    color: var(--muted);
    font-size: var(--t-2);
    font-weight: 400;
  }
  .num {
    text-align: right;
    font-variant-numeric: tabular-nums;
  }
  .share {
    width: 40%;
    padding: 0 var(--s-6);
  }
  .bar {
    display: flex;
    height: 10px;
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
