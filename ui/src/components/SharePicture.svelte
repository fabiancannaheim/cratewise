<script lang="ts">
  // The landscape for others (D-109): look at exactly what they get, choose what is in it, save it.
  import { Image, Orbit } from '@lucide/svelte'
  import { api, errorText, saveBlob, saveFrom } from '../lib/api'
  import { toast } from '../lib/toast.svelte'
  import { ui } from '../lib/ui.svelte'
  import SharedLand, { type Picture } from './charts/SharedLand.svelte'
  import Dialog from './Dialog.svelte'
  import Skeleton from './Skeleton.svelte'

  let { families, onclose }: { families: { id: number; name: string; color: number }[]; onclose: () => void } = $props()

  type Shown = Picture & { offered: { key: string; name: string }[] }
  let title = $state(localStorage.getItem('cratewise.picture-title') ?? '')
  let genres = $state(true)
  let numbers = $state(true)
  let without = $state<string[]>([])
  let offered = $state.raw<Shown['offered']>([])
  let shown = $state.raw<Shown | null>(null)
  let error = $state<string | null>(null)
  let saving = $state(false)
  let land = $state<ReturnType<typeof SharedLand>>()

  const wish = $derived({
    families: genres ? families.map((f) => ({ id: f.id, color: f.color })) : [],
    numbers,
    views: without.length ? offered.map((v) => v.key).filter((k) => !without.includes(k)) : null,
    light: ui.light,
  })
  $effect(() => {
    const body = wish
    let gone = false
    api.post<Shown>('/api/picture', body).then(
      (r) => {
        if (gone) return
        shown = r
        offered = r.offered
        error = null
      },
      (e) => !gone && (error = errorText(e)),
    )
    return () => (gone = true)
  })
  const inside = $derived.by(() => {
    if (!shown) return ''
    const what = [
      title.trim() ? 'the title' : '',
      `how many songs lie where${numbers ? '' : ' (only in proportion, no numbers)'}, in ${shown.views.length} ${shown.views.length === 1 ? 'view' : 'views'}`,
      shown.genres.length ? `these genre names: ${shown.genres.map((g) => g.name).join(', ')}` : '',
    ]
    return what.filter(Boolean).join('; ')
  })
  const turn = (key: string) => (without = without.includes(key) ? without.filter((k) => k !== key) : [...without, key])

  async function save(make: () => Promise<unknown>, done: string) {
    saving = true
    localStorage.setItem('cratewise.picture-title', title)
    try {
      await make()
      toast(done)
    } catch (e) {
      toast(`It couldn't be saved: ${errorText(e)}`, { tone: 'error' })
    } finally {
      saving = false
    }
  }
  const page = () => save(() => saveFrom('/api/picture/file', { ...wish, title }), 'The page is in your downloads. It opens in any browser.')
  const image = (w: number, h: number) =>
    save(async () => {
      const made = await land?.image(w, h)
      if (!made) throw new Error('there is no picture yet')
      saveBlob(made, `cratewise-${shown?.views.length ? 'landscape' : 'library'}-${w}x${h}.png`)
    }, 'The image is in your downloads.')
</script>

<Dialog title="Share your landscape" width="68rem" {onclose}>
  {#if error}
    <p class="error" role="alert">The picture didn't load: {error}</p>
  {:else if !shown}
    <Skeleton height="420px" radius="var(--radius-lg)" />
  {:else if !offered.length}
    <p>There are too few analyzed songs for a landscape yet. Analyze your library first.</p>
  {:else}
    <div class="see">
      {#if shown.views.length}<SharedLand bind:this={land} data={{ ...shown, title }} />{:else}<p class="none">Choose at least one view.</p>{/if}
    </div>
    <div class="set">
      <label class="title">Title <input bind:value={title} maxlength="60" placeholder="A music library" /></label>
      <label><input type="checkbox" bind:checked={genres} disabled={!families.length} /> Genres</label>
      <label><input type="checkbox" bind:checked={numbers} /> Numbers of songs</label>
    </div>
    <fieldset>
      <legend>Views</legend>
      {#each offered as v (v.key)}
        <label><input type="checkbox" checked={!without.includes(v.key)} onchange={() => turn(v.key)} /> {v.name}</label>
      {/each}
    </fieldset>
    <p class="inside"><b>In the page:</b> {inside}. <b>Not in it:</b> songs, artists, files, folders, music. Nothing is uploaded: you get a file and decide who receives it.</p>
  {/if}
  {#snippet buttons()}
    <button onclick={onclose}>Close</button>
    <button disabled={saving || !shown?.views.length} onclick={() => image(1920, 1080)}><Image size={16} /> Wide image</button>
    <button disabled={saving || !shown?.views.length} onclick={() => image(1080, 1350)}><Image size={16} /> Tall image</button>
    <button class="primary" disabled={saving || !shown?.views.length} onclick={page}><Orbit size={16} /> Interactive page</button>
  {/snippet}
</Dialog>

<style>
  .see {
    height: min(480px, 52vh);
    padding: var(--s-5);
    border: 1px solid var(--border);
    border-radius: var(--radius-lg);
    background: var(--bg);
  }
  .none {
    display: grid;
    height: 100%;
    place-items: center;
  }
  .set,
  fieldset {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-2) var(--s-6);
    margin: var(--s-5) 0 0;
  }
  fieldset {
    padding: 0;
    border: 0;
  }
  legend {
    float: left;
    padding: 0;
    color: var(--muted);
  }
  label {
    display: inline-flex;
    align-items: center;
    gap: var(--s-3);
    min-height: var(--control);
  }
  .title {
    flex: 1;
  }
  .title input {
    flex: 1;
    min-width: 12rem;
  }
  .inside {
    margin: var(--s-5) 0 0;
    font-size: var(--t-2);
    color: var(--muted);
  }
  .inside b {
    color: var(--text);
    font-weight: 600;
  }
</style>
