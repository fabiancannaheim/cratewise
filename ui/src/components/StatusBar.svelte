<script lang="ts">
  import { onMount } from 'svelte'
  import { api, type Stats } from '../lib/api'
  import { duration } from '../lib/format'
  import { activeJob, eta, jobState, JOB_LABELS, whenJobFinishes } from '../lib/jobs.svelte'
  import { player, seek, stop, toggle } from '../lib/player.svelte'

  const job = $derived(activeJob())
  const pct = $derived(job && job.total ? Math.min(100, (100 * job.done) / job.total) : 0)

  let problems = $state<number | null>(null)

  async function loadProblems() {
    try {
      const s = await api.get<Stats>('/api/stats')
      const p = s.problems
      problems = p.fake_lossless + p.duplicate_groups + p.open_issues
    } catch {
      problems = null
    }
  }

  onMount(() => {
    loadProblems()
    return whenJobFinishes(loadProblems)
  })

  function onSeek(e: Event) {
    seek(Number((e.target as HTMLInputElement).value))
  }
</script>

<footer>
  <div class="player">
    {#if player.track}
      <button class="small" onclick={toggle} title="Play / pause (space)">{player.playing ? '❚❚' : '▶'}</button>
      <div class="now">
        <div class="name" title="{player.track.artist} – {player.track.title}">
          {player.track.artist ?? ''} – {player.track.title ?? ''}{player.track.mix ? ` (${player.track.mix})` : ''}
        </div>
        {#if player.error}
          <div class="error small-text">{player.error}</div>
        {:else}
          <input
            type="range"
            min="0"
            max={player.duration || 1}
            step="0.1"
            value={player.time}
            oninput={onSeek}
            aria-label="Position"
          />
        {/if}
      </div>
      <span class="time mono">{player.loading ? '…' : `${duration(player.time)} / ${duration(player.duration)}`}</span>
      <button class="small" onclick={stop} title="Close player">✕</button>
    {:else}
      <span class="muted">Nothing playing</span>
    {/if}
  </div>

  <div class="job">
    {#if job}
      <a href="#/jobs">{JOB_LABELS[job.kind] ?? job.kind}{job.status === 'paused' ? ' (paused)' : ''}</a>
      <span class="muted">{job.message ?? ''}</span>
      {#if job.total}
        <div class="progress bar"><div style="width: {pct}%"></div></div>
        <span class="mono">{job.done.toLocaleString()} / {job.total.toLocaleString()}</span>
        <span class="muted">{eta(job)}</span>
      {/if}
    {:else if !jobState.connected}
      <span class="muted">Connecting…</span>
    {:else}
      <span class="muted">No job running</span>
    {/if}
  </div>

  <div class="problems">
    {#if problems}
      <a href="#/overview" class="tone-warn">{problems.toLocaleString()} open problems</a>
    {/if}
  </div>
</footer>

<style>
  footer {
    grid-column: 1 / -1;
    display: grid;
    grid-template-columns: minmax(320px, 1.2fr) 1.5fr auto;
    gap: 1.5rem;
    align-items: center;
    padding: 0.4rem 1rem;
    background: var(--surface);
    border-top: 1px solid var(--border);
    min-height: 52px;
    font-size: 0.9rem;
  }
  .player,
  .job {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    min-width: 0;
  }
  .now {
    flex: 1;
    min-width: 0;
  }
  .name {
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .now input {
    width: 100%;
    padding: 0;
    accent-color: var(--accent);
  }
  .small-text {
    font-size: 0.8rem;
  }
  .time {
    white-space: nowrap;
  }
  .bar {
    flex: 1;
    min-width: 80px;
  }
  .job span {
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
</style>
