<script lang="ts">
  // Club check (M20): is anything in these playlists going to sound wrong on a big system?
  import { CircleCheck, OctagonAlert, TriangleAlert } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { api, errorText, type ClubCheck } from '../lib/api'
  import { count, plural } from '../lib/format'
  import { jobState, whenJobFinishes } from '../lib/jobs.svelte'
  import { clock, listenAt } from '../lib/clubmarks.svelte'
  import { href } from '../lib/router.svelte'
  import type { LeaveOut } from '../lib/usb.svelte'
  import Select from './Select.svelte'

  let { playlists, open = false, leave, onleave }: {
    playlists: number[]
    open?: boolean
    /** Before an export: which of these songs stay behind. */
    leave?: LeaveOut
    onleave?: (v: LeaveOut) => void
  } = $props()

  let result = $state<ClubCheck | null>(null)
  let error = $state<string | null>(null)
  const problems = $derived(result?.found.filter((t) => t.level === 'problem').length ?? 0)
  const choices = $derived<{ value: LeaveOut; label: string }[]>([
    { value: 'none', label: result?.found.length === 1 ? 'Export it anyway' : 'Export them all' },
    ...(problems && problems < result!.found.length ? [{ value: 'problems' as const, label: `Leave out the ${count(problems)} with a problem` }] : []),
    { value: 'all', label: result?.found.length === 1 ? 'Leave it out' : `Leave out all ${count(result?.found.length ?? 0)}` },
  ])
  const key = $derived(playlists.join(','))

  let runs = $state(0) // goes up when a job ends: ask again
  onMount(() => whenJobFinishes(() => runs++))
  const busy = $derived(jobState.jobs.some((j) => j.kind === 'analyze' && ['queued', 'running'].includes(j.status)))
  async function checkRest() {
    try {
      await api.post('/api/jobs', { kind: 'analyze', params: { track_ids: result!.unchecked, club: true } })
    } catch (e) {
      error = errorText(e)
    }
  }

  let turn = 0
  $effect(() => {
    const ids = key ? key.split(',').map(Number) : []
    const mine = ++turn
    void runs
    if (!ids.length) {
      result = null
      return
    }
    api.post<ClubCheck>('/api/playlists/check', { playlists: ids }).then(
      (r) => mine === turn && ((result = r), (error = null)),
      (e) => mine === turn && ((result = null), (error = errorText(e))),
    )
  })
</script>

{#if error}
  <p class="error" role="alert">{error}</p>
{:else if result?.tracks}
  <section aria-label="Club check">
    <h2>Club check</h2>
    <p>
      {#if result.ready}<CircleCheck size={15} class="tone-ok" /> {result.ready === result.tracks ? 'All' : count(result.ready)} of {plural(result.tracks, 'song')} ready for the club{:else}None of {plural(result.tracks, 'song')} passed yet{/if}
    </p>
    {#if result.unchecked.length}
      <p>
        <span class="muted">{plural(result.unchecked.length, 'song')} not checked yet. Each is read once more, a few seconds per song.</span>
        <button class="small" onclick={checkRest} disabled={busy}>{busy ? 'Checking…' : 'Check now'}</button>
      </p>
    {/if}
    {#if result.found.length}
      {#if leave && onleave}
        <p>
          <span>{plural(result.found.length, 'song')} may sound wrong:</span>
          <Select label="Songs the check found something in" value={choices.some((c) => c.value === leave) ? leave : 'none'} options={choices} onchange={onleave} />
        </p>
      {/if}
      <details open={open || result.found.some((t) => t.level === 'problem')}>
        <summary>{plural(result.found.length, 'song')} to look at</summary>
        <ul>
          {#each result.found as t (t.id)}
            <li>
              {#if t.level === 'problem'}<OctagonAlert size={15} class="tone-bad" /><span class="sr-only">Problem:</span>{:else}<TriangleAlert size={15} class="tone-warn" />{/if}
              <div>
                <a href={href('library', { track: t.id })}>{t.artist || '?'} – {t.title}{t.mix ? ` (${t.mix})` : ''}</a>
                {#each t.reasons as r (r.kind)}
                  <div class="muted">{r.text}{#if r.at != null}{' '}<button class="link" onclick={() => listenAt(t, r.at!)}>Listen at {clock(r.at)}</button>{/if}</div>
                {/each}
              </div>
            </li>
          {/each}
        </ul>
      </details>
    {/if}
  </section>
{/if}

<style>
  section {
    margin: var(--s-6) 0;
  }
  h2 {
    margin: 0 0 var(--s-4);
    font-size: var(--t-3);
  }
  p {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: var(--s-3);
    margin: 0 0 var(--s-4);
  }
  ul {
    display: grid;
    gap: var(--s-5);
    margin: var(--s-4) 0 0;
    padding: 0;
    list-style: none;
  }
  li {
    display: flex;
    gap: var(--s-4);
  }
  li > :global(svg) {
    flex: none;
    margin-top: var(--s-1);
  }
</style>
