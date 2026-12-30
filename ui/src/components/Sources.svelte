<script lang="ts">
  // The sources of song details as rows: what each gives, how far it is, one button (D-133). On "Song info" and in
  // the setup guide.
  import { AudioLines, AudioWaveform, Check, Disc3, Drum, Globe, Sparkles } from '@lucide/svelte'
  import type { Component, Snippet } from 'svelte'
  import { onMount } from 'svelte'
  import { bytes, plural } from '../lib/format'
  import { eta, whenJobFinishes } from '../lib/jobs.svelte'
  import { href } from '../lib/router.svelte'
  import { allowLookup, bySound, loadSources, lookupNeeds, running, sources as s, startJob } from '../lib/sources.svelte'
  import DiscogsData from './DiscogsData.svelte'
  import Loading from './Loading.svelte'
  import SoundModels from './SoundModels.svelte'

  let { show, under = 2, keys }: { show: 'listen' | 'online'; /** The level of the heading above. */ under?: 1 | 2; /** Where to enter keys; without it a link to Settings. */ keys?: Snippet } = $props()

  onMount(() => {
    void loadSources()
    return whenJobFinishes(() => void loadSources())
  })
  let open = $state<string | null>(null)
  const idn = $derived(s.online?.identify ?? {})
  const found = $derived((idn.auto ?? 0) + (idn.accepted ?? 0))
  const songs = $derived(s.bags?.songs ?? 0)
  const left = $derived(songs - (s.bags?.listened ?? 0))
  const unmeasured = $derived((s.measured?.songs ?? 0) - (s.measured?.done ?? 0))
  const fresh = $derived(idn.not_tried ?? 0)
  const month = $derived(s.discogs?.dump ? new Date(Number(s.discogs.dump.slice(0, 4)), Number(s.discogs.dump.slice(4, 6)) - 1).toLocaleDateString('en', { month: 'long', year: 'numeric' }) : '')
</script>

{#snippet row(icon: Component<{ size?: number; strokeWidth?: number }>, name: string, gives: string, done: number, total: number, kinds: string[], state: string, action: Snippet, id: string, more: Snippet | null)}
  {@const Icon = icon}
  {@const job = kinds.map(running).find(Boolean)}
  <li>
    <span class="ic"><Icon size={24} strokeWidth={1.6} /></span>
    <div class="what">
      <svelte:element this={under === 1 ? 'h2' : 'h3'}>{name}</svelte:element>
      <p>{gives}</p>
      {#if job}
        <progress max={job.total || 1} value={job.total ? (job.done ?? 0) : undefined} aria-label="{name}: progress"></progress>
        <span class="small muted num" aria-live="polite">{job.status === 'queued' ? 'Waiting for its turn' : [job.total ? `${Math.floor((100 * (job.done ?? 0)) / job.total)} %` : 'Working', eta(job)].filter(Boolean).join(', ')}</span>
      {:else}
        {#if total && done}<span class="bar" aria-hidden="true"><i style:width="{(100 * done) / total}%"></i></span>{/if}
        <span class="small muted num">{#if total && done >= total}<span class="tone-ok"><Check size={14} /></span> {/if}{state}</span>
      {/if}
    </div>
    <div class="act">
      {#if job}<a class="button" href={href('jobs')}>See progress</a>{:else}{@render action()}{/if}
      {#if more}<button class="ghost" aria-expanded={open === id} onclick={() => (open = open === id ? null : id)}>{open === id ? 'Less' : 'Details'}</button>{/if}
    </div>
    {#if more && open === id}<div class="more">{@render more()}</div>{/if}
  </li>
{/snippet}

{#snippet listenDo()}{#if left > 0}<button class="primary" onclick={() => startJob('analyze')}>Listen to {plural(left, 'song')}</button>{/if}{/snippet}
{#snippet measuredDo()}{#if s.measured && unmeasured > 0}<button class={{ primary: left <= 0 }} onclick={() => startJob('analyze', { parts: true })}>Measure {plural(unmeasured, 'song')}</button>{/if}{/snippet}
{#snippet soundDo()}
  {#if s.sound && !s.sound.installed}<button onclick={() => (open = 'sound')}>{s.sound.tracks_heard ? 'Get the models again' : 'Set up'}</button>
  {:else if s.sound && s.sound.tracks > s.sound.tracks_heard}<button onclick={() => startJob('analyze')}>Listen to {plural(s.sound.tracks - s.sound.tracks_heard, 'song')}</button>{/if}
{/snippet}
{#snippet soundMore()}<SoundModels />{/snippet}
{#snippet lookupDo()}
  {#if lookupNeeds() === 'switch'}<button class="primary" onclick={() => allowLookup(true)}>Switch on</button>
  {:else if lookupNeeds() === 'keys'}{#if keys}<button onclick={() => (open = 'lookup')}>Enter the keys</button>{:else}<a class="button" href={href('settings', { to: 'online' })}>Enter the keys</a>{/if}
  {:else if fresh}<button class="primary" onclick={() => startJob('identify', { again: false })}>Look up {plural(fresh, 'song')}</button>
  {:else}<button title="Everything you haven’t confirmed or rejected yourself" onclick={() => startJob('identify', { again: true })}>Look up all again</button>{/if}
{/snippet}
{#snippet lookupMore()}
  <p class="muted">Sent are only the numbers these services give a song{bySound() ? ', its length and a fingerprint of its sound' : ''}. Never your audio, file names or playlists. Found details only fill gaps: your tags and your own edits always win. It takes about 3 seconds per song.</p>
  {#if (idn.review ?? 0) + (idn.none ?? 0) + (idn.failed ?? 0)}
    <p class="num">{#if idn.review}<a href={href('review', { kind: 'recording' })}>{idn.review.toLocaleString()} to check</a>, {/if}{((idn.none ?? 0) + (idn.rejected ?? 0)).toLocaleString()} not found{idn.failed ? `, ${idn.failed.toLocaleString()} failed` : ''}</p>
  {/if}
  {#if keys}{@render keys()}{:else}<p><a href={href('settings', { to: 'online' })}>{bySound() ? 'Switches and keys' : 'Also recognise songs by their sound (needs two free keys)'}</a></p>{/if}
{/snippet}
{#snippet discogsDo()}<button class={{ primary: !s.discogs?.dump }} onclick={() => (open = 'discogs')}>{s.discogs?.dump ? 'Look again…' : 'Look up…'}</button>{/snippet}
{#snippet discogsMore()}<DiscogsData />{/snippet}
{#snippet aiDo()}{#if s.ai?.enabled && s.ai.key}<a class="button" href={href('library')}>Pick songs</a>{:else}<a class="button" href={href('settings', { to: 'ai' })}>Set up</a>{/if}{/snippet}

{#if s.error || !s.bags || !s.online || !s.sound || !s.discogs}
  <Loading error={s.error} onretry={loadSources} rows={3} />
{:else}
  <ul>
    {#if show === 'listen'}
      {@render row(AudioWaveform, 'Tempo, key and quality', 'BPM, key, energy, loudness, waveform, and whether a file sounds as good as it claims.', s.bags.listened, songs, ['analyze', 'scan'], `${s.bags.listened.toLocaleString()} of ${plural(songs, 'song')}`, listenDo, 'listen', null)}
      {#if s.measured}{@render row(Drum, 'Groove, bass and structure', 'Swing, percussion, syncopation, bass line, kick, and where breaks and drops are.', s.measured.done, s.measured.songs, ['analyze'], `${s.measured.done.toLocaleString()} of ${plural(s.measured.songs, 'song')}${unmeasured > 0 ? '. The others have no values yet. It takes about 5 seconds per song' : ''}`, measuredDo, 'measured', null)}{/if}
      {@render row(AudioLines, 'How it sounds', 'Moods, voice, songs that sound alike, and better genre suggestions.', s.sound.tracks_heard, s.sound.tracks, ['sound_models'], s.sound.installed || s.sound.tracks_heard ? `${s.sound.tracks_heard.toLocaleString()} of ${plural(s.sound.tracks, 'song')}${s.sound.installed ? '' : '. New songs need the models, which aren’t on this computer'}` : `Needs a free download of ${bytes(s.sound.size_bytes)}`, soundDo, 'sound', soundMore)}
    {:else}
      {@render row(Disc3, 'Discogs', 'Genre, label, catalogue number and year. The best source for genres of electronic music.', s.discogs.dump ? s.discogs.found : 0, s.discogs.tracks, ['discogs'], s.discogs.dump ? `${s.discogs.found.toLocaleString()} of ${plural(s.discogs.tracks, 'song')} found, data of ${month}` : 'No account needed. About 11 GB to download, half an hour or more', discogsDo, 'discogs', discogsMore)}
      {@render row(Globe, bySound() ? 'MusicBrainz and AcoustID' : 'MusicBrainz', 'Artist, title, mix, label, year and missing covers.', lookupNeeds() === 'switch' ? 0 : found, songs, ['identify'], lookupNeeds() === 'switch' ? `Off. It asks musicbrainz.org about your songs, without an account${found ? `. ${plural(found, 'song')} found earlier` : ''}` : lookupNeeds() === 'keys' ? 'AcoustID needs its two free keys' : `${found.toLocaleString()} of ${plural(songs, 'song')} recognised${fresh ? `, ${fresh.toLocaleString()} not tried yet` : ''}`, lookupDo, 'lookup', lookupMore)}
      {#if !keys}{@render row(Sparkles, 'AI web search', 'Label, catalogue number and year for the few songs no database knows. You pick the songs in the library.', 0, 0, ['ai_facts'], 'About 2 cents per song, paid through your own AI account', aiDo, 'ai', null)}{/if}
    {/if}
  </ul>
{/if}

<style>
  .small { font-size: var(--t-2); }
  ul {
    display: grid;
    gap: var(--s-4);
    margin: 0;
    padding: 0;
    list-style: none;
  }
  li {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr) auto;
    align-items: center;
    gap: var(--s-4) var(--s-6);
    padding: var(--s-6);
    border-radius: var(--radius-lg);
    background: var(--surface);
  }
  .ic { color: var(--accent); }
  .what :is(h2, h3) {
    margin: 0;
    font-size: var(--t-3);
  }
  .what p {
    margin: var(--s-1) 0 var(--s-3);
    max-width: 68ch;
    color: var(--muted);
  }
  .bar,
  progress {
    display: block;
    width: min(320px, 100%);
    height: 6px;
    margin-bottom: var(--s-3);
  }
  .bar {
    border-radius: var(--r-full);
    background: var(--surface-3);
    overflow: hidden;
  }
  .bar i {
    display: block;
    height: 100%;
    background: var(--ok-fill);
  }
  .act {
    display: flex;
    align-items: center;
    gap: var(--s-3);
  }
  .more {
    grid-column: 2 / -1;
    padding-top: var(--s-5);
    border-top: 1px solid var(--border);
  }
</style>
