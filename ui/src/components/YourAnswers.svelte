<script lang="ts">
  // What the user said about songs, as a file for another library, and such a file back in (D-114).
  import { onMount } from 'svelte'
  import { api, download, errorText, type Job } from '../lib/api'
  import { count } from '../lib/format'
  import { whenJobDone } from '../lib/jobs.svelte'
  import { toast } from '../lib/toast.svelte'

  type Summary = { songs: number; comparisons: number; genres: number; waiting: number }
  type Taken = { why?: string; tree: 'taken' | 'added'; songs: number; found: number; waiting: number }

  let have = $state<Summary | null>(null)
  let busy = $state<'' | 'save' | 'read'>('')
  let input: HTMLInputElement

  const songs = (n: number) => `${count(n)} ${n === 1 ? 'song' : 'songs'}`

  async function load() {
    try {
      have = await api.get<Summary>('/api/answers')
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }
  onMount(() => void load())

  async function save() {
    busy = 'save'
    try {
      await download('/api/answers/file')
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
    busy = ''
  }

  async function chosen() {
    const file = input.files?.[0]
    input.value = '' // the same file can be chosen again
    if (!file) return
    busy = 'read'
    try {
      const id = (await api.send<{ job_id: number }>('/api/answers/open', file)).job_id
      const job = await new Promise<Job>((done) => whenJobDone(id, done))
      const got = job.result as unknown as Taken | null
      if (!got || got.why) toast(got?.why ?? job.message ?? 'The file could not be read.', { tone: 'error' })
      else
        toast(
          `Taken in: answers about ${songs(got.found)}${got.waiting ? `, ${count(got.waiting)} more wait for their song` : ''}. ` +
            (got.tree === 'taken' ? 'Your genre tree is here too.' : 'Genres you did not have were added.'),
        )
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
    busy = ''
    await load()
  }
</script>

<h1>Your answers</h1>
<p class="lead">
  Your genre tree, every yes and no, labels, corrected details and comparisons. They stay when a song leaves the library,
  and return when it comes back, even under another name: Cratewise knows it by its sound.
</p>
{#if have}
  <p role="status">
    {songs(have.songs)} with your answers, {count(have.comparisons)} comparisons, {count(have.genres)} genres.
    {#if have.waiting}{songs(have.waiting)} {have.waiting === 1 ? 'is' : 'are'} not in the library at the moment; the answers wait.{/if}
  </p>
{/if}
<div class="part">
  <div>
    <h2>Take them with you</h2>
    <p>A readable file for another Cratewise. It holds artist, title and sound of the songs, but no folders and no music.</p>
  </div>
  <button disabled={!!busy} onclick={save}>{busy === 'save' ? 'Saving…' : 'Save as a file'}</button>
</div>
<div class="part">
  <div>
    <h2>Take in a file</h2>
    <p>Answers you gave here stay as they are. The database is copied first.</p>
  </div>
  <button disabled={!!busy} onclick={() => input.click()}>{busy === 'read' ? 'Reading…' : 'Choose a file…'}</button>
  <input type="file" accept=".json" bind:this={input} onchange={chosen} aria-label="A file with answers" tabindex="-1" class="sr-only" />
</div>

<style>
  p {
    margin: 0;
    color: var(--muted);
  }
  .lead {
    margin-bottom: var(--s-4);
  }
  .part {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--s-6);
    padding: var(--s-5) 0;
    border-top: 1px solid var(--border);
  }
  .part:first-of-type {
    margin-top: var(--s-5);
  }
</style>
