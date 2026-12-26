<script lang="ts">
  // "Is this the right recording?" (M12): files the online identification wasn't sure
  // about. Pick the right one, or "none of these" (never asked again). A yes fills the
  // file's empty details from MusicBrainz; the file's own tags and your edits still win.
  import { Check, X } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { api, errorText } from '../lib/api'
  import { refreshCounts } from '../lib/counts.svelte'
  import { duration } from '../lib/format'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { href } from '../lib/router.svelte'
  import { toast } from '../lib/toast.svelte'
  import { announceEdit } from '../lib/values'

  type Cand = { mbid: string; title: string; artist: string; duration_s: number | null; score: number; diff_s: number | null; names_agree: boolean }
  type Item = {
    track_id: number
    recording_mbid: string | null
    reason: string
    artist: string | null
    title: string | null
    mix: string | null
    duration_s: number | null
    filename: string
    candidates: Cand[]
  }

  let { onchanged }: { onchanged: () => void } = $props()

  const STEP = 20

  let items = $state<Item[]>([])
  let total = $state(0)
  let shown = $state(STEP)
  let busy = $state(false)

  async function load() {
    try {
      const r = await api.get<{ items: Item[]; total: number }>('/api/identify/review', { limit: 500 })
      items = r.items
      total = r.total
    } catch {
      /* the rest of the page still works */
    }
  }

  onMount(() => {
    load()
    return whenJobFinishes(load)
  })

  // Files whose best guess is the same recording (usually copies) answer together.
  const groups = $derived.by(() => {
    const m = new Map<string, Item[]>()
    for (const it of items) {
      const k = it.recording_mbid ?? `t${it.track_id}`
      m.set(k, [...(m.get(k) ?? []), it])
    }
    return [...m.values()]
  })

  async function decide(ids: number[], mbid: string | null, what: string) {
    busy = true
    try {
      await api.post('/api/identify/decide', { track_ids: ids, recording_mbid: mbid })
      toast(what)
      announceEdit()
      await load()
      refreshCounts()
      onchanged()
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    } finally {
      busy = false
    }
  }

  const pct = (s: number) => `${Math.round(s * 100)} %`
  const n = (k: number) => `${k} file${k === 1 ? '' : 's'}`
</script>

{#if groups.length}
  <section class="ident">
    <p class="muted small">
      Is this the right recording? Found online, but not certain enough to fill in by itself. Pick the right one, or say none fits (not asked again). Each
      link opens MusicBrainz.
    </p>
    {#each groups.slice(0, shown) as g (g[0].track_id)}
      <div class="card group">
        <ul class="files">
          {#each g as it (it.track_id)}
            <li>
              <a href={href('library', { track: it.track_id })}
                ><strong>{it.artist ?? '?'} – {it.title ?? it.filename}</strong>{#if it.mix}{' '}<span class="muted">{it.mix}</span>{/if}</a
              >
              <span class="muted small">{duration(it.duration_s)} · {it.filename}</span>
            </li>
          {/each}
        </ul>
        <p class="small warnline">{g[0].reason}</p>
        <table class="plain">
          <thead class="sr-only"><tr><th>Recording</th><th>Length</th><th>Match</th><th>Decide</th></tr></thead>
          <tbody>
            {#each g[0].candidates as c (c.mbid)}
              <tr>
                <td>
                  <a href={`https://musicbrainz.org/recording/${c.mbid}`} target="_blank" rel="noreferrer">{c.artist || '?'} – {c.title || 'untitled'}</a>
                </td>
                <td class="num muted small">{duration(c.duration_s)}{#if c.diff_s && c.diff_s > 3}{' '}<span class="faint">({Math.round(c.diff_s)} s off)</span>{/if}</td>
                <td class="num muted small">{pct(c.score)}</td>
                <td class="act">
                  <button
                    class="small"
                    disabled={busy}
                    aria-label={`This one: ${c.artist} – ${c.title}`}
                    onclick={() => decide(g.map((i) => i.track_id), c.mbid, `Identified ${n(g.length)} as ${c.title}.`)}><Check size={13} /> This one</button
                  >
                </td>
              </tr>
            {/each}
          </tbody>
        </table>
        <div class="foot">
          <button class="small" disabled={busy} onclick={() => decide(g.map((i) => i.track_id), null, `${n(g.length)}: none of these.`)}
            ><X size={13} /> None of these{g.length > 1 ? ` (${g.length} files)` : ''}</button
          >
        </div>
      </div>
    {/each}
    {#if groups.length > shown}<button onclick={() => (shown += STEP)}>Show more ({(groups.length - shown).toLocaleString()} left{total > items.length ? ', and more after those' : ''})</button>{/if}
  </section>
{/if}

<style>
  .ident {
    margin-bottom: var(--s-6);
  }
  p {
    margin: 0 0 var(--s-4);
  }
  .group {
    padding: var(--s-5) var(--s-5);
    margin-bottom: var(--s-4);
  }
  .files {
    list-style: none;
    margin: 0 0 var(--s-2);
    padding: 0;
  }
  .files li {
    display: flex;
    gap: var(--s-4);
    align-items: baseline;
    flex-wrap: wrap;
  }
  .files a {
    color: var(--text);
    text-decoration: none;
  }
  .warnline {
    color: var(--muted);
  }
  table {
    width: 100%;
  }
  td {
    padding: var(--s-2) var(--s-3);
  }
  .num {
    text-align: right;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
    width: 6rem;
  }
  .act {
    text-align: right;
    white-space: nowrap;
    width: 7.5rem;
  }
  .foot {
    display: flex;
    justify-content: flex-end;
    margin-top: var(--s-2);
  }
</style>
