<script lang="ts">
  // The drawer's "Found online" part (M12): which MusicBrainz recording this file is,
  // how sure Cratewise is, and the user's say ("not this recording", "look up again").
  import { ExternalLink, RotateCcw, X } from '@lucide/svelte'
  import { api, errorText } from '../lib/api'
  import { refreshCounts } from '../lib/counts.svelte'
  import { duration } from '../lib/format'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { href } from '../lib/router.svelte'
  import { toast } from '../lib/toast.svelte'
  import { announceEdit } from '../lib/values'

  type Identity = {
    state: 'auto' | 'accepted' | 'review' | 'rejected' | 'none' | 'failed'
    recording_mbid: string | null
    release_mbid: string | null
    score: number | null
    length_diff_s: number | null
    via: string | null
    reason: string | null
    decided_at: string | null
    looked_up_at: string
    recording: { title: string; artist: string; length_s: number | null; first_release: string | null; isrcs: string[]; releases: number } | null
    release: { title: string; date: string | null; label: string | null; catalog_no: string | null } | null
  }

  let { trackId, onchange }: { trackId: number; onchange?: () => void } = $props()

  let id = $state<Identity | null>(null)
  let loaded = $state(false)

  async function load(tid: number) {
    try {
      const d = await api.get<Identity | null>(`/api/tracks/${tid}/identity`)
      if (tid === trackId) {
        id = d
        loaded = true
      }
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  $effect(() => {
    loaded = false
    load(trackId)
  })
  $effect(() => whenJobFinishes(() => load(trackId)))

  async function lookUp() {
    try {
      if (id) await api.post('/api/identify/forget', { track_ids: [trackId] })
      await api.post('/api/jobs', { kind: 'identify', params: { track_ids: [trackId] } })
      toast('Looking it up online…')
      await load(trackId)
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  async function notThis() {
    try {
      await api.post('/api/identify/decide', { track_ids: [trackId], recording_mbid: null })
      toast('Not this recording: its details are removed and it isn’t looked up again.')
      announceEdit()
      refreshCounts()
      onchange?.()
      await load(trackId)
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }

  const good = $derived(id && (id.state === 'auto' || id.state === 'accepted'))
</script>

{#if loaded}
  {#if !id}
    <p class="small muted">Not looked up yet.</p>
    <button class="small" onclick={lookUp}>Identify online</button>
  {:else if good && id.recording}
    <p>
      <a href={`https://musicbrainz.org/recording/${id.recording_mbid}`} target="_blank" rel="noreferrer"
        >{id.recording.artist} – {id.recording.title} <ExternalLink size={11} /></a
      >
    </p>
    <p class="small muted">
      {#if id.state === 'accepted'}You confirmed it{:else}Found by {id.via === 'isrc' ? 'the ISRC tag' : `its sound (${Math.round((id.score ?? 0) * 100)} %)`}{/if}
      {#if id.recording.length_s} · {duration(id.recording.length_s)}{/if}
      {#if id.recording.first_release} · first released {id.recording.first_release}{/if}
    </p>
    {#if id.release}
      <p class="small">
        <a href={`https://musicbrainz.org/release/${id.release_mbid}`} target="_blank" rel="noreferrer">{id.release.title}</a>
        {#if id.release.label} · {id.release.label}{/if}{#if id.release.catalog_no && id.release.catalog_no !== '[none]'} · {id.release.catalog_no}{/if}
        {#if id.recording.releases > 1}<span class="faint"> · also on {id.recording.releases - 1} other release{id.recording.releases === 2 ? '' : 's'}</span>{/if}
      </p>
    {/if}
    <p class="small faint">Fills only empty or junk details; the file's tags and your edits win. Sources show next to each detail above.</p>
    <div class="btns">
      <button class="small" onclick={notThis}><X size={13} /> Not this recording</button>
    </div>
  {:else if id.state === 'review'}
    <p class="small">Not certain: {id.reason}</p>
    <a class="button small" href={href('review', { kind: 'recording', track: trackId })}>Answer on Review</a>
  {:else}
    <p class="small muted">
      {#if id.state === 'failed'}The lookup failed: {id.reason} It's tried again next time.{:else}{id.reason}{/if}
    </p>
    <button class="small" onclick={lookUp}><RotateCcw size={13} /> Look up again</button>
  {/if}
{/if}

<style>
  p {
    margin: 0 0 var(--s-2);
  }
  .btns {
    display: flex;
    gap: var(--s-3);
  }
</style>
