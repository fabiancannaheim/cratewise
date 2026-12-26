<script lang="ts">
  // The review list (M11, D-035): suggestions Cratewise isn't sure enough about to use on
  // its own. Accept one and it's shown from then on; reject it and it isn't offered again.
  // In M11 they come from other copies of the same song; later from MusicBrainz, Discogs …
  import { Check, CheckCheck, ExternalLink, Network, PanelRightOpen, Sparkles, X } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import Artwork from '../components/Artwork.svelte'
  import EmptyState from '../components/EmptyState.svelte'
  import PageHeader from '../components/PageHeader.svelte'
  import PlayIcon from '../components/PlayIcon.svelte'
  import ReviewGenres from '../components/ReviewGenres.svelte'
  import ReviewIdentify from '../components/ReviewIdentify.svelte'
  import { api, errorText } from '../lib/api'
  import { refreshCounts } from '../lib/counts.svelte'
  import { duration } from '../lib/format'
  import { jobState, whenJobFinishes } from '../lib/jobs.svelte'
  import { fromList, play, player, type Playing } from '../lib/player.svelte'
  import { href } from '../lib/router.svelte'
  import { toast } from '../lib/toast.svelte'
  import { announceEdit, sourceName, unconfirmed, type ReviewItem, type Suggestion } from '../lib/values'

  const PAGE = 50

  let items = $state<ReviewItem[]>([])
  let total = $state(0)
  let loaded = $state(false)
  let error = $state<string | null>(null)
  let busy = $state(new Set<number>())
  let genreCount = $state(0)
  let identCount = $state(0)

  async function load() {
    try {
      const r = await api.get<{ items: ReviewItem[]; total: number }>('/api/review', { limit: PAGE })
      items = r.items
      total = r.total
      error = null
    } catch (e) {
      error = errorText(e)
    } finally {
      loaded = true
    }
  }

  onMount(() => {
    load()
    return whenJobFinishes((job) => {
      load()
      if (job.kind !== 'genre_hints') return
      const n = (job.result as { genre_questions?: number } | null)?.genre_questions ?? 0
      if (job.status !== 'completed') toast(job.message ?? 'That stopped.', { tone: 'error' })
      else toast(n ? `${n.toLocaleString()} genre${n === 1 ? '' : 's'} suggested from your library.` : 'No clear genre found among your other tracks.')
    })
  })

  const suggesting = $derived(jobState.jobs.some((j) => j.kind === 'genre_hints' && ['queued', 'running'].includes(j.status)))
  async function suggestGenres() {
    try {
      await api.post('/api/jobs', { kind: 'genre_hints', params: {} })
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  const asPlaying = (i: ReviewItem): Playing => ({
    id: i.track_id,
    artist: i.artist,
    title: i.title,
    mix: i.mix,
    duration_s: i.duration_s,
    has_artwork: i.has_artwork,
  })
  const list = $derived(fromList(items.map(asPlaying)))

  async function decide(suggestions: Suggestion[], accept: boolean) {
    const ids = suggestions.map((s) => s.id)
    busy = new Set([...busy, ...ids])
    try {
      await api.post('/api/review/decide', { ids, accept })
      // Accepting one value of a field rejects the other suggestions for it.
      const fields = new Map(suggestions.map((s) => [s.id, s.field]))
      items = items
        .map((it) => {
          const decidedFields = new Set(it.suggestions.filter((s) => fields.has(s.id)).map((s) => s.field))
          const left = it.suggestions.filter((s) => !fields.has(s.id) && !(accept && decidedFields.has(s.field)))
          return { ...it, suggestions: left }
        })
        .filter((it) => it.suggestions.length)
      await load() // the true numbers (and the next page, if any)
      announceEdit()
      refreshCounts()
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    } finally {
      busy = new Set([...busy].filter((id) => !ids.includes(id)))
    }
  }

  async function acceptPage() {
    const all = sure(items.flatMap((i) => i.suggestions))
    await decide(all, true)
    toast(`Accepted ${all.length} suggestion${all.length === 1 ? '' : 's'}.`)
  }

  /** "Accept all" leaves out what Cratewise couldn't confirm: those need a look each. */
  const sure = (list: Suggestion[]) => list.filter((s) => !unconfirmed(s))

  function site(url: string): string {
    try {
      return new URL(url).hostname.replace(/^www\./, '')
    } catch {
      return ''
    }
  }

  function now(s: Suggestion): string {
    return s.current === null || s.current === '' ? '' : String(s.current)
  }
</script>

<div class="page">
  <PageHeader
    title="Review"
    subtitle="Suggestions for missing or wrong details. Accept the right ones; rejected ones aren't offered again. Your music files stay as they are."
  >
    <button onclick={suggestGenres} disabled={suggesting} title="Compare tracks without a real genre with the rest of your library"><Network size={15} /> {suggesting ? 'Comparing…' : 'Suggest genres'}</button>
    {#if items.length > 1}
      <button onclick={acceptPage} title="Accept every suggestion shown on this page, except the ones marked “not confirmed”"
        ><CheckCheck size={15} /> Accept all details ({sure(items.flatMap((i) => i.suggestions)).length})</button
      >
    {/if}
  </PageHeader>

  <ReviewIdentify bind:count={identCount} />
  <ReviewGenres bind:count={genreCount} />

  {#if error}
    <p class="error">{error}</p>
  {:else if loaded && !items.length && (genreCount || identCount)}
    <!-- only genre suggestions right now -->
  {:else if loaded && !items.length}
    <EmptyState
      icon={Sparkles}
      title="Nothing to review"
      text="When a file has no tags but another copy of the same song does, Cratewise suggests the details here. Run “Find duplicates” to look for them."
    />
  {:else}
    {#if total > items.length}
      <p class="muted small">Showing {items.length} of {total.toLocaleString()} tracks; the next ones appear as you go.</p>
    {/if}
    <ul class="cards">
      {#each items as it (it.track_id)}
        <li class="card">
          <div class="head">
            <Artwork trackId={it.track_id} size={44} seed={it.filename} />
            <button
              class="icon play"
              onclick={() => play(asPlaying(it), { list })}
              title="Listen"
              aria-label={`Listen to ${it.filename}`}><PlayIcon playing={player.track?.id === it.track_id && player.playing} size={13} /></button
            >
            <div class="who">
              <div class="name">
                {#if it.artist || it.title}<strong>{it.title ?? '?'}</strong>{#if it.mix}{' '}<span class="muted">{it.mix}</span>{/if}
                  <div class="muted">{it.artist ?? 'Unknown artist'}</div>
                {:else}<strong>No details yet</strong>{/if}
              </div>
              <div class="faint small file" title={it.rel_path ?? it.filename}>{it.filename} · {duration(it.duration_s)}</div>
            </div>
            <span class="spacer"></span>
            <a class="icon" href={href('library', { track: it.track_id })} title="Open in the library" aria-label="Open in the library"
              ><PanelRightOpen size={15} /></a
            >
            {#if sure(it.suggestions).length > 1}
              <button class="small" disabled={it.suggestions.some((s) => busy.has(s.id))} onclick={() => decide(sure(it.suggestions), true)}
                ><Check size={13} /> Accept all</button
              >
            {/if}
          </div>
          <table class="plain sugg">
            <thead class="sr-only"><tr><th>Detail</th><th>Now</th><th>Suggested</th><th>From</th><th>Decide</th></tr></thead>
            <tbody>
              {#each it.suggestions as s (s.id)}
                <tr>
                  <td class="field muted">{s.label}</td>
                  <td class="now">
                    {#if now(s)}<span class="old">{now(s)}</span>{:else}<span class="faint">empty</span>{/if}
                  </td>
                  <td class="new"><strong>{s.value}</strong>
                    {#if s.quote}<div class="quote small muted" title={s.quote}>“{s.quote}”</div>{/if}
                  </td>
                  <td class="from small muted">
                    {#if s.source === 'copy'}
                      <a href={href('library', { track: s.source_ref ?? '' })} title={s.ref_filename ?? ''}
                        >{sourceName(s.source)}{#if s.ref_filename}: {s.ref_filename}{/if}</a
                      >
                    {:else if s.url}
                      <a href={s.url} target="_blank" rel="noreferrer">{sourceName(s.source)}: {site(s.url)} <ExternalLink size={11} /></a>
                    {:else}{sourceName(s.source)}{/if}
                    {#if s.source === 'llm'}
                      <div class={unconfirmed(s) ? 'tone-warn' : 'tone-ok'}>{unconfirmed(s) ? 'Not confirmed: check the page' : 'Quote found on the page'}</div>
                    {/if}
                  </td>
                  <td class="act">
                    <button class="small ok" disabled={busy.has(s.id)} onclick={() => decide([s], true)} aria-label={`Accept ${s.label}: ${s.value}`}
                      ><Check size={13} /> Accept</button
                    >
                    <button class="icon" disabled={busy.has(s.id)} onclick={() => decide([s], false)} title="Reject" aria-label={`Reject ${s.label}: ${s.value}`}
                      ><X size={14} /></button
                    >
                  </td>
                </tr>
              {/each}
            </tbody>
          </table>
        </li>
      {/each}
    </ul>
  {/if}
</div>

<style>
  .cards {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: var(--s-5);
  }
  .card {
    padding: var(--s-5) var(--s-5);
  }
  .head {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    margin-bottom: var(--s-3);
  }
  .who {
    min-width: 0;
  }
  .name {
    line-height: 1.3;
  }
  .file {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    max-width: 40rem;
  }
  .spacer {
    flex: 1;
  }
  .sugg {
    width: 100%;
  }
  .sugg td {
    padding: var(--s-2) var(--s-3);
    vertical-align: middle;
  }
  .field {
    width: 7.5rem;
  }
  .now {
    width: 28%;
  }
  .old {
    color: var(--muted);
    text-decoration: line-through;
    text-decoration-color: var(--faint);
  }
  .from {
    max-width: 16rem;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .quote {
    max-width: 32rem;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .act {
    text-align: right;
    white-space: nowrap;
  }
</style>
