<script lang="ts">
  // Now and after, side by side. With `picks` every detail can be left out or swapped.
  import { ArrowRight, ExternalLink } from '@lucide/svelte'
  import type { Detail, Question, Song } from '../../lib/review.svelte'
  import { href } from '../../lib/router.svelte'

  let { q, song, picks = null, onpick, small = false }: {
    q: Question
    song: Song
    /** Ids of the values that will be used. */
    picks?: Set<number> | null
    onpick?: (d: Detail) => void
    small?: boolean
  } = $props()

  type Row = { label: string; now: string; next: string; d?: Detail }
  const rows = $derived<Row[]>(
    q.kind === 'genre'
      ? [{ label: 'Genre', now: song.genre_names ?? '', next: q.name! }]
      : (song.values ?? []).map((d) => ({ label: d.label, now: d.now == null ? '' : String(d.now), next: d.value, d })),
  )
  const site = (url: string) => {
    try {
      return new URL(url).hostname.replace(/^www\./, '')
    } catch {
      return 'the page'
    }
  }
</script>

<ul class={{ small }}>
  {#each rows as r, i (r.d?.id ?? r.label)}
    {@const off = !!r.d && !!picks && !picks.has(r.d.id)}
    <li class={{ off }}>
      {#if r.d && picks && rows.length > 1}
        <label title="Use this one (key {i + 1})"><input type="checkbox" checked={!off} onchange={() => onpick?.(r.d!)} /><span class="what">{r.label}</span></label>
      {:else}<span class="what">{r.label}</span>{/if}
      <span class="old clip" title={r.now}>{r.now || 'empty'}</span>
      <ArrowRight size={small ? 14 : 18} color="var(--faint)" aria-label="becomes" />
      <strong class="clip" title={r.next}>{r.next}</strong>
      {#if !small && r.d && (r.d.quote || r.d.url || r.d.ref_filename)}
        <span class="source clip">
          {#if r.d.quote}“{r.d.quote}”{/if}
          {#if r.d.url}<a href={r.d.url} target="_blank" rel="noreferrer">{site(r.d.url)} <ExternalLink size={13} /></a>{/if}
          {#if r.d.source === 'copy' && r.d.ref_filename}From <a href={href('library', { track: r.d.source_ref ?? '' })}>{r.d.ref_filename}</a>{/if}
        </span>
      {/if}
    </li>
  {/each}
</ul>

<style>
  ul {
    display: grid;
    grid-template-columns: max-content fit-content(38%) max-content minmax(0, 1fr);
    gap: var(--s-4) var(--s-6);
    margin: 0;
    padding: 0;
    list-style: none;
    font-size: var(--t-4);
  }
  li {
    display: grid;
    grid-column: 1 / -1;
    grid-template-columns: subgrid;
    align-items: center;
  }
  .what,
  .old {
    color: var(--muted);
  }
  .what {
    font-size: var(--t-2);
  }
  label {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    min-height: var(--control);
    cursor: pointer;
  }
  strong {
    font-weight: 600;
  }
  .off strong {
    color: var(--faint);
    font-weight: 400;
    text-decoration: line-through;
  }
  .source {
    grid-column: 2 / -1;
    color: var(--muted);
    font-size: var(--t-2);
  }
  .small {
    gap: var(--s-2) var(--s-5);
    font-size: var(--t-3);
  }
</style>
