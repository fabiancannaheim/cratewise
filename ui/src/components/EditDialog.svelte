<script lang="ts">
  // Set one detail on many tracks at once ("label = Kompakt for these 30"). Your value
  // wins over the tag and survives rescans; the files stay as they are (D-035).
  import { onMount } from 'svelte'
  import { api, errorText } from '../lib/api'
  import { toast } from '../lib/toast.svelte'
  import { announceEdit, PLACEHOLDER, type FieldInfo } from '../lib/values'

  let { ids, onclose }: { ids: number[]; onclose: () => void } = $props()

  let fields = $state<FieldInfo[]>([])
  let field = $state('label')
  let value = $state('')
  let mode = $state<'set' | 'clear' | 'reset'>('set')
  let copies = $state(true)
  let saving = $state(false)
  let error = $state<string | null>(null)
  let first: HTMLSelectElement | undefined = $state()

  onMount(async () => {
    try {
      fields = await api.get<FieldInfo[]>('/api/fields')
    } catch (e) {
      error = errorText(e)
    }
    first?.focus()
  })

  const info = $derived(fields.find((f) => f.field === field))
  const n = $derived(ids.length)
  const what = $derived(`${n.toLocaleString()} track${n === 1 ? '' : 's'}`)

  async function save(e: SubmitEvent) {
    e.preventDefault()
    if (mode === 'set' && !value.trim()) {
      error = 'Type a value, or choose "leave it empty".'
      return
    }
    saving = true
    error = null
    try {
      const r = await api.put<{ tracks: number; copies: number }>('/api/tracks/fields', {
        track_ids: ids,
        field,
        value: mode === 'set' ? value.trim() : mode === 'clear' ? '' : null,
        copies,
      })
      const label = info?.label ?? field
      const also = r.copies ? ` and ${r.copies} other cop${r.copies === 1 ? 'y' : 'ies'}` : ''
      toast(
        mode === 'reset'
          ? `${label}: ${what}${also} use the tag again.`
          : `${label} saved for ${what}${also}.`,
      )
      announceEdit()
      onclose()
    } catch (err) {
      error = errorText(err)
    } finally {
      saving = false
    }
  }

  function keydown(e: KeyboardEvent) {
    if (e.key === 'Escape') {
      e.preventDefault()
      e.stopPropagation()
      onclose()
    }
  }
</script>

<svelte:window onkeydown={keydown} />

<div class="backdrop">
  <div class="dialog card" role="dialog" aria-modal="true" aria-labelledby="ed-title">
  <form onsubmit={save}>
    <h2 id="ed-title">Edit {what}</h2>
    <label class="field">
      <span>Detail</span>
      <select bind:this={first} bind:value={field}>
        {#each fields as f (f.field)}<option value={f.field}>{f.label}</option>{/each}
      </select>
    </label>
    <fieldset>
      <legend class="sr-only">What to do</legend>
      <label class="opt"><input type="radio" bind:group={mode} value="set" /> Set to</label>
      {#if mode === 'set'}
        <input class="value" bind:value aria-label="New value" placeholder={info ? PLACEHOLDER[info.kind] : ''} />
      {/if}
      <label class="opt"><input type="radio" bind:group={mode} value="clear" /> Leave it empty (hide a wrong tag)</label>
      <label class="opt"><input type="radio" bind:group={mode} value="reset" /> Use the tag again (remove my value)</label>
    </fieldset>
    <label class="opt"><input type="checkbox" bind:checked={copies} /> Also for other copies of these songs</label>
    <p class="faint small">Saved in Cratewise only; the music files stay as they are.</p>
    {#if error}<p class="error small" role="alert">{error}</p>{/if}
    <div class="buttons">
      <button type="button" onclick={onclose}>Cancel</button>
      <button type="submit" class="primary" disabled={saving || !fields.length}>{saving ? 'Saving…' : 'Save'}</button>
    </div>
  </form>
  </div>
</div>

<style>
  .backdrop {
    position: fixed;
    inset: 0;
    background: rgb(0 0 0 / 0.45);
    display: grid;
    place-items: center;
    z-index: 50;
  }
  .dialog {
    width: min(26rem, 92vw);
    padding: 1.25rem;
  }
  form {
    display: flex;
    flex-direction: column;
    gap: 0.7rem;
  }
  h2 {
    margin: 0;
    font-size: 1.1rem;
  }
  .field {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
  }
  .field span {
    color: var(--muted);
    font-size: 0.85rem;
  }
  fieldset {
    border: 0;
    padding: 0;
    margin: 0;
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
  }
  .opt {
    display: flex;
    align-items: center;
    gap: 0.4rem;
  }
  .value {
    margin-left: 1.5rem;
  }
  .small {
    font-size: 0.8rem;
    margin: 0;
  }
  .buttons {
    display: flex;
    justify-content: flex-end;
    gap: 0.5rem;
  }
</style>
