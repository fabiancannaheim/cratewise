<script lang="ts">
  // Club check (M20): is anything in these playlists going to sound wrong on a big system?
  // The USB page checks by itself (`auto`); on a playlist a button starts it.
  import { CircleCheck, OctagonAlert, ShieldCheck, TriangleAlert } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { api, errorText, type ClubCheck, type ClubFound } from '../lib/api'
  import { count, plural } from '../lib/format'
  import { jobState, whenJobFinishes } from '../lib/jobs.svelte'
  import { fromList, play, player, seek } from '../lib/player.svelte'
  import { href } from '../lib/router.svelte'

  let { playlists, auto = false }: { playlists: number[]; auto?: boolean } = $props()

  let asked = $state(false)
  let result = $state<ClubCheck | null>(null)
  let error = $state<string | null>(null)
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
    if (!ids.length || !(auto || asked)) {
      result = null
      return
    }
    api.post<ClubCheck>('/api/playlists/check', { playlists: ids }).then(
      (r) => mine === turn && ((result = r), (error = null)),
      (e) => mine === turn && ((result = null), (error = errorText(e))),
    )
  })

  const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`

  /** Start a little before, so the fault is heard coming. */
  function listen(t: ClubFound, at: number) {
    const from = Math.max(0, at - 3)
    if (player.track?.id === t.id) {
      seek(from)
      if (!player.playing) play(t)
    } else play(t, { startAt: from, list: fromList([t]) })
  }
</script>

{#if !auto && !asked}
  <button onclick={() => (asked = true)} title="Looks for cut-off files, dropouts, weak sound and bass that disappears in mono"><ShieldCheck size={15} /> Check for the club</button>
{:else if error}
  <p class="error" role="alert">{error}</p>
{:else if result?.tracks}
  <section aria-label="Club check">
    <h3>Club check</h3>
    <p>
      {#if result.ready}<CircleCheck size={15} class="tone-ok" /> {result.ready === result.tracks ? 'All' : count(result.ready)} of {plural(result.tracks, 'track')} ready for the club{:else}None of {plural(result.tracks, 'track')} passed yet{/if}
    </p>
    {#if result.unchecked.length}
      <p>
        <span class="muted">{plural(result.unchecked.length, 'track')} not checked yet. Each is read once more, a few seconds per track.</span>
        <button class="small" onclick={checkRest} disabled={busy}>{busy ? 'Checking…' : 'Check now'}</button>
      </p>
    {/if}
    {#if result.found.length}
      <details open={!auto || result.found.some((t) => t.level === 'problem')}>
        <summary>{plural(result.found.length, 'track')} to look at</summary>
        <ul>
          {#each result.found as t (t.id)}
            <li>
              {#if t.level === 'problem'}<OctagonAlert size={15} class="tone-bad" /><span class="sr-only">Problem:</span>{:else}<TriangleAlert size={15} class="tone-warn" />{/if}
              <div>
                <a href={href('library', { track: t.id })}>{t.artist || '?'} – {t.title}{t.mix ? ` (${t.mix})` : ''}</a>
                {#each t.reasons as r (r.kind)}
                  <div class="muted">{r.text}{#if r.at != null}{' '}<button class="link" onclick={() => listen(t, r.at!)}>Listen at {clock(r.at)}</button>{/if}</div>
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
  h3 {
    margin: 0 0 var(--s-4);
    font-size: var(--t-4);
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
