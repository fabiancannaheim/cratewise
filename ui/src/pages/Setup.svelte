<script lang="ts">
  // The setup guide (D-133): from an empty Cratewise to one's own genres, step by step. Every step can be skipped, the
  // whole guide too, and it goes on where it was left.
  import { ArrowLeft, ArrowRight, Check, ShieldCheck } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { api, errorText } from '../lib/api'
  import { plural } from '../lib/format'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { href, navigate, route } from '../lib/router.svelte'
  import { loadSources, running, setGuide, sources as s, startJob, stepDone, STEPS, type Step } from '../lib/sources.svelte'
  import FolderPicker from '../components/FolderPicker.svelte'
  import OnlineServices from '../components/OnlineServices.svelte'
  import Sources from '../components/Sources.svelte'
  import SpotifyConnect from '../components/SpotifyConnect.svelte'

  let { onadded, first = false }: { onadded: () => void; /** No music folder yet: this is the first screen of all. */ first?: boolean } = $props()

  const NAMES: Record<Step, string> = { folder: 'Your music', listen: 'Listen to it', lookup: 'Fill the gaps', playlists: 'Your playlists', genres: 'Your genres' }
  const asked = $derived(route.page === 'setup' ? (route.params.get('step') as Step | 'end' | null) : null)
  const at = $derived<Step | 'end'>(first ? 'folder' : asked === 'end' || STEPS.includes(asked as Step) ? asked! : (STEPS.find((x) => !stepDone(x)) ?? 'end'))
  const i = $derived(at === 'end' ? STEPS.length : STEPS.indexOf(at))

  let path = $state('')
  let busy = $state(false)
  let error = $state<string | null>(null)
  let heading: HTMLElement | undefined = $state()

  onMount(() => {
    void loadSources()
    return whenJobFinishes(() => void loadSources())
  })

  const go = (n: number) => {
    navigate('setup', { step: STEPS[n] ?? 'end' })
    heading?.focus()
  }
  async function start(guided: boolean) {
    busy = true
    error = null
    try {
      await api.post('/api/roots', { path: path.trim() })
      // Jobs run one after another: the analysis starts when the scan is done.
      await api.post('/api/jobs', { kind: 'scan' })
      await api.post('/api/jobs', { kind: 'analyze' })
      setGuide(guided ? 'on' : 'done')
      if (guided) navigate('setup', { step: 'listen' })
      else navigate('library')
      onadded()
      void loadSources()
    } catch (e) {
      error = errorText(e)
    } finally {
      busy = false
    }
  }
  function leave(page = 'overview') {
    setGuide('done')
    navigate(page)
  }
  const working = $derived(['scan', 'analyze', 'discogs', 'identify'].some((k) => running(k)))
  // Nothing left to do here: on. Otherwise the step itself is the main thing, and going on is skipping.
  const onward = $derived(at !== 'end' && (stepDone(at) || !!running('analyze') || (at === 'lookup' && working)))
  const bars = Array.from({ length: 60 }, (_, n) => 6 + 60 * Math.abs(Math.sin(n * 0.9) * Math.sin(n / 19.1)))
</script>

<div class="page">
  <div class="setup">
    <nav aria-label="Steps">
      <ol>
        {#each STEPS as x, n (x)}
          <li class={{ on: at === x, done: stepDone(x) }}>
            <button class="ghost" disabled={first && n > 0} aria-current={at === x ? 'step' : undefined} onclick={() => !first && go(n)}>
              <span class="dot">{#if stepDone(x)}<Check size={14} strokeWidth={3} />{:else}{n + 1}{/if}</span>{NAMES[x]}{#if stepDone(x)}<span class="sr-only"> (done)</span>{/if}
            </button>
          </li>
        {/each}
      </ol>
      {#if !first && at !== 'end'}<button class="link" onclick={() => leave()}>Leave the guide</button>{/if}
    </nav>

    <section>
      {#if at === 'folder'}
        {#if first}
          <svg class="mark" viewBox="0 0 360 72" aria-hidden="true">{#each bars as h, n (n)}<rect x={n * 6} y={36 - h / 2} width="3.5" height={h} rx="1.75" style:fill={n % 7 === 3 ? 'var(--wave-mid)' : 'var(--wave-low)'} />{/each}</svg>
          <h1 bind:this={heading} tabindex="-1">Welcome to Cratewise</h1>
          <p class="lead">Pick the folder with your music. In five small steps Cratewise gets to know it, and you make it yours.</p>
        {:else}
          <h1 bind:this={heading} tabindex="-1">Your music</h1>
          <p class="lead">{plural(s.bags?.songs ?? 0, 'song')} so far. Add more folders whenever you like.</p>
          <ul class="roots">{#each s.roots as r (r.id)}<li><Check size={16} /> {r.path}</li>{/each}</ul>
        {/if}
        <label for="folder">{first ? 'Music folder' : 'Another folder'}</label>
        <FolderPicker bind:value={path} />
        {#if error}<p class="error" role="alert">{error}</p>{/if}
        <p class="calm"><ShieldCheck size={16} /> Nothing in the folder is changed, moved or deleted.</p>
        <div class="go">
          {#if first}
            <button class="primary big" disabled={!path.trim() || busy} onclick={() => start(true)}>{busy ? 'Starting…' : 'Start'} <ArrowRight size={18} /></button>
            <button class="big ghost" disabled={!path.trim() || busy} onclick={() => start(false)}>Start without the guide</button>
          {:else}
            {#if path.trim()}<button class="big" disabled={busy} onclick={() => start(true)}>Add this folder</button>{/if}
            <button class="primary big" onclick={() => go(1)}>Next <ArrowRight size={18} /></button>
          {/if}
        </div>
      {:else if at === 'listen'}
        <h1 bind:this={heading} tabindex="-1">Cratewise listens to your music</h1>
        <p class="lead">Tempo and key take 1–2 seconds per song. It goes on in the background, so you don’t have to wait here.</p>
        <Sources show="listen" under={1} />
      {:else if at === 'lookup'}
        <h1 bind:this={heading} tabindex="-1">Fill the gaps</h1>
        <p class="lead">Free databases know the genre, label and year of many songs. The more they find, the better the first guess for your genres. Start both; they run one after the other.</p>
        <Sources show="online" under={1} {keys} />
      {:else if at === 'playlists'}
        <h1 bind:this={heading} tabindex="-1">Your playlists</h1>
        <p class="lead">Do you collect songs on Spotify? Cratewise shows which of them you own and rebuilds the playlist from your files. If not, go on.</p>
        <SpotifyConnect guided />
        {#if s.spotify?.connected}<p><a class="button" href={href('playlists', { import: '1' })}>Choose playlists</a></p>{/if}
      {:else if at === 'genres'}
        <h1 bind:this={heading} tabindex="-1">Your genres</h1>
        {#if s.bags?.bags}
          <p class="lead">Your music is packed into {plural(s.bags.bags, 'bag')}. You can repack them whenever you like.</p>
          <div class="go"><a class="button big" href={href('bags')}>Pack again</a></div>
        {:else}
          <p class="lead">If all your music had to go into a few record bags, which would they be? Cratewise lays out a first guess from your songs, and you change what feels wrong. It takes about ten minutes.</p>
          {#if working}<p class="calm">Cratewise is still finding out about your songs. The first guess gets better when it is done. The Overview reminds you of this step.</p>{/if}
          <div class="go"><a class={['button', 'big', { primary: !working }]} href={href('bags')}>Pack my music <ArrowRight size={18} /></a></div>
        {/if}
      {:else}
        <h1 bind:this={heading} tabindex="-1">Cratewise is ready</h1>
        <p class="lead">{STEPS.every(stepDone) ? 'Everything is set up.' : 'You can come back to the steps you left out at any time.'} What would you like to do first?</p>
        <ul class="next">
          <li><button onclick={() => leave('library')}><b>Browse your library</b><span>Filter by tempo, key, genre and sound</span></button></li>
          <li><button onclick={() => leave('games')}><b>Play a genre game</b><span>A few minutes of listening, and your genres get clearer</span></button></li>
          <li><button onclick={() => leave('duplicates')}><b>Find songs you have twice</b><span>Hear which copy is better</span></button></li>
          <li><button onclick={() => leave('usb')}><b>Fill a USB stick</b><span>Playlists for the players in the club</span></button></li>
        </ul>
      {/if}

      {#if !first && at !== 'folder'}
        <div class="foot">
          <button onclick={() => go(i - 1)}><ArrowLeft size={16} /> Back</button>
          {#if at === 'end'}<button class="primary" onclick={() => leave()}>Go to the Overview</button>
          {:else}<button class={onward ? { primary: at !== 'genres' } : 'ghost'} onclick={() => go(i + 1)}>{onward ? 'Next' : 'Skip for now'} <ArrowRight size={16} /></button>{/if}
        </div>
      {/if}
    </section>
  </div>
</div>

{#snippet keys()}<OnlineServices />{/snippet}

<style>
  .setup {
    display: grid;
    grid-template-columns: 208px minmax(0, 760px);
    gap: var(--s-9);
    max-width: 1100px;
    margin: var(--s-8) auto;
  }
  ol,
  ul {
    display: grid;
    gap: var(--s-3);
    margin: 0;
    padding: 0;
    list-style: none;
  }
  nav button {
    justify-content: flex-start;
    gap: var(--s-5);
    width: 100%;
  }
  nav .link { margin-top: var(--s-7); width: auto; }
  .dot {
    display: grid;
    place-items: center;
    width: 26px;
    height: 26px;
    border-radius: 50%;
    background: var(--surface-3);
    font-size: var(--t-1);
  }
  .on button { background: var(--surface-2); color: var(--text); }
  .on .dot { background: var(--accent); color: var(--accent-text); }
  .done .dot { background: var(--ok-fill); color: var(--on-status); }
  .mark {
    width: 100%;
    margin-bottom: var(--s-7);
  }
  h1 {
    margin: 0 0 var(--s-4);
    font-size: var(--t-6);
    line-height: 1.15;
    outline: none;
  }
  .lead {
    max-width: 60ch;
    margin: 0 0 var(--s-7);
    font-size: var(--t-4);
    color: var(--muted);
  }
  label {
    display: block;
    margin-bottom: var(--s-3);
    font-weight: 600;
  }
  .roots { margin-bottom: var(--s-7); }
  .roots li,
  .calm {
    display: flex;
    align-items: center;
    gap: var(--s-4);
    color: var(--muted);
  }
  .roots li { overflow-wrap: anywhere; }
  .go {
    display: flex;
    flex-wrap: wrap;
    gap: var(--s-4);
    margin-top: var(--s-7);
  }
  .next { grid-template-columns: 1fr 1fr; gap: var(--s-5); }
  .next button {
    display: grid;
    justify-items: start;
    align-content: center;
    gap: var(--s-2);
    width: 100%;
    height: 100%;
    padding: var(--s-6);
    text-align: left;
    white-space: normal;
  }
  .next span { color: var(--muted); font-weight: 400; }
  .foot {
    display: flex;
    justify-content: space-between;
    margin-top: var(--s-8);
    padding-top: var(--s-6);
    border-top: 1px solid var(--border);
  }
</style>
