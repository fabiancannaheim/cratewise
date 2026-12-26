<script lang="ts">
  // Suggested details (M11, D-035): values Cratewise isn't sure enough about to use on its
  // own. Accept one and it's shown from then on; reject it and it isn't offered again.
  import { Check, CheckCheck, ExternalLink, PanelRightOpen, X } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import Artwork from './Artwork.svelte'
  import PlayIcon from './PlayIcon.svelte'
  import { api, errorText } from '../lib/api'
  import { refreshCounts } from '../lib/counts.svelte'
  import { duration } from '../lib/format'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { fromList, play, player, type Playing } from '../lib/player.svelte'
  import { href, route } from '../lib/router.svelte'
  import { toast } from '../lib/toast.svelte'
  import { announceEdit, sourceName, unconfirmed, type ReviewItem, type Suggestion } from '../lib/values'

  const PAGE = 50

  let { onchanged }: { onchanged: () => void } = $props()

  let items = $state<ReviewItem[]>([])
  let fields = $state<{ field: string; label: string; tracks: number }[]>([])
  let field = $state(route.params.get('field') ?? '') // from “What got filled” on Overview
  let total = $state(0)
  let loaded = $state(false)
  let error = $state<string | null>(null)
  let busy = $state(new Set<number>())

  // Answering keeps what is on screen: as many are loaded again as were shown.
  async function load(keep = items.length) {
    try {
      const r = await api.get<{ items: ReviewItem[]; total: number; fields: typeof fields }>('/api/review', {
        limit: Math.min(500, Math.max(PAGE, keep)),
        field: field || null,
      })
      if (field && !r.total && r.fields.length) {
        field = '' // the last one of this kind is answered
        return void (await load(0))
      }
      ;({ items, total, fields } = r)
      error = null
    } catch (e) {
      error = errorText(e)
    } finally {
      loaded = true
    }
  }

  async function more() {
    try {
      const r = await api.get<{ items: ReviewItem[]; total: number }>('/api/review', { limit: PAGE, offset: items.length, field: field || null })
      const have = new Set(items.map((i) => i.track_id))
      items = [...items, ...r.items.filter((i) => !have.has(i.track_id))]
      total = r.total
    } catch (e) {
      error = errorText(e)
    }
  }

  function pick(f: string) {
    field = f
    load(0)
  }

  onMount(() => {
    load()
    return whenJobFinishes(() => void load())
  })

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
      const decided = new Map(suggestions.map((s) => [s.id, s.field]))
      items = items
        .map((it) => {
          const decidedFields = new Set(it.suggestions.filter((s) => decided.has(s.id)).map((s) => s.field))
          const left = it.suggestions.filter((s) => !decided.has(s.id) && !(accept && decidedFields.has(s.field)))
          return { ...it, suggestions: left }
        })
        .filter((it) => it.suggestions.length)
      await load() // the true numbers
      announceEdit()
      refreshCounts()
      onchanged()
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

{#if error}
  <p class="error">{error}</p>
{:else if loaded && items.length}
  <div class="bar">
    <div class="chips" role="group" aria-label="Which detail">
      <button class={['small', { on: !field }]} aria-pressed={!field} onclick={() => pick('')}>Everything</button>
      {#each fields as x (x.field)}
        <button class={['small', { on: field === x.field }]} aria-pressed={field === x.field} onclick={() => pick(x.field)}
          >{x.label} <span class="n">{x.tracks.toLocaleString()}</span></button
        >
      {/each}
    </div>
    <span class="spacer"></span>
    {#if items.length > 1}
      <button onclick={acceptPage} title="Accept every suggestion listed below, except the ones marked “not confirmed”"
        ><CheckCheck size={15} /> Accept {items.length < total ? `these ${items.length}` : 'all'} ({sure(items.flatMap((i) => i.suggestions)).length} details)</button
      >
    {/if}
  </div>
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
    {#if items.length < total}<button class="more" onclick={more}>Show more ({(total - items.length).toLocaleString()} left)</button>{/if}
{/if}

<style>
  .bar {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    margin-bottom: var(--s-5);
  }
  .chips {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-3);
  }
  .chips .on {
    background: var(--accent-row);
    color: var(--text);
    box-shadow: inset 0 0 0 1px var(--accent);
  }
  .chips .n {
    color: var(--muted);
    font-variant-numeric: tabular-nums;
  }
  .more {
    margin-top: var(--s-5);
  }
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
