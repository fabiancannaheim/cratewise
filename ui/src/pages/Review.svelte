<script lang="ts">
  // Everything Cratewise found but wants you to decide, one tab per kind, so a thousand
  // genre questions never hide the rest: details (M11), genres (M15, M24), recordings (M12).
  import { Network, Sparkles } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import EmptyState from '../components/EmptyState.svelte'
  import PageHeader from '../components/PageHeader.svelte'
  import ReviewDetails from '../components/ReviewDetails.svelte'
  import ReviewGenres from '../components/ReviewGenres.svelte'
  import ReviewIdentify from '../components/ReviewIdentify.svelte'
  import { api, errorText } from '../lib/api'
  import { jobState, whenJobFinishes } from '../lib/jobs.svelte'
  import { replaceParams, route } from '../lib/router.svelte'
  import { toast } from '../lib/toast.svelte'

  type Counts = { tracks: number; genres: number; identify: number }
  const TABS: { id: string; label: string; count: keyof Counts; none: string }[] = [
    { id: 'details', label: 'Details', count: 'tracks', none: 'When another copy of a song or a website knows a missing detail, and it isn’t certain, it is asked here.' },
    { id: 'genres', label: 'Genres', count: 'genres', none: '“Suggest genres” compares tracks without a real genre with the rest of your library.' },
    { id: 'recordings', label: 'Recordings', count: 'identify', none: 'When a song is looked up online and several recordings fit, you pick the right one here.' },
  ]

  let counts = $state<Counts | null>(null)
  let error = $state<string | null>(null)

  const wanted = $derived(TABS.find((t) => t.id === route.params.get('tab')))
  // Without a choice: the first tab with something to do. It stays put when that one is done.
  let first = $state('details')
  const tab = $derived(wanted ?? TABS.find((t) => t.id === first)!)

  async function count(start = false) {
    try {
      counts = await api.get<Counts>('/api/review/count')
      if (start) first = TABS.find((t) => counts![t.count])?.id ?? 'details'
      error = null
    } catch (e) {
      error = errorText(e)
    }
  }

  onMount(() => {
    count(true)
    return whenJobFinishes((job) => {
      count()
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

  function go(id: string) {
    replaceParams(new URLSearchParams({ tab: id }))
  }
</script>

<div class="page review">
  <PageHeader
    title="Review"
    subtitle="Suggestions that need your yes or no. Rejected ones aren't offered again. Your music files stay as they are."
  >
    <button onclick={suggestGenres} disabled={suggesting} title="Compare tracks without a real genre with the rest of your library"><Network size={15} /> {suggesting ? 'Comparing…' : 'Suggest genres'}</button>
  </PageHeader>

  {#if error}
    <p class="error">{error}</p>
  {:else if counts}
    <div class="tabs" role="tablist" aria-label="Kind of suggestion">
      {#each TABS as t (t.id)}
        <button role="tab" id="tab-{t.id}" aria-controls="review-panel" aria-selected={tab.id === t.id} onclick={() => go(t.id)}>{t.label} <span class="muted num">{counts[t.count].toLocaleString()}</span></button>
      {/each}
    </div>
    <div class={['panel', { split: tab.id === 'genres' }]} role="tabpanel" id="review-panel" aria-labelledby="tab-{tab.id}" tabindex="-1">
      {#if !counts[tab.count]}
        <EmptyState icon={Sparkles} title="Nothing to review here" text={tab.none} />
      {:else if tab.id === 'details'}<ReviewDetails onchanged={count} />
      {:else if tab.id === 'genres'}<ReviewGenres onchanged={count} />
      {:else}<ReviewIdentify onchanged={count} />{/if}
    </div>
  {/if}
</div>

<style>
  .review {
    display: flex;
    flex-direction: column;
    overflow: hidden;
    padding-bottom: 0;
  }
  .panel {
    flex: 1;
    min-height: 0;
    margin-right: calc(var(--s-8) * -1);
    padding: 0 var(--s-8) var(--s-8) 0;
    overflow: auto;
  }
  .panel.split {
    overflow: hidden;
    padding-bottom: 0;
  }
  .panel:focus {
    outline: none;
  }
</style>
