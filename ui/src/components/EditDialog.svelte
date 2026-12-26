<script lang="ts">
  // Set one detail on many tracks at once ("label = Kompakt for these 30"). Your value
  // wins over the tag and survives rescans; the files stay as they are (D-035).
  import { onMount } from 'svelte'
  import { api, errorText } from '../lib/api'
  import { toast } from '../lib/toast.svelte'
  import Dialog from './Dialog.svelte'
  import Select from './Select.svelte'
  import { announceEdit, PLACEHOLDER, type FieldInfo } from '../lib/values'

  let { ids, onclose }: { ids: number[]; onclose: () => void } = $props()

  let fields = $state<FieldInfo[]>([])
  let field = $state('label')
  let value = $state('')
  let mode = $state<'set' | 'clear' | 'reset'>('set')
  let copies = $state(true)
  let saving = $state(false)
  let error = $state<string | null>(null)

  onMount(async () => {
    try {
      fields = await api.get<FieldInfo[]>('/api/fields')
    } catch (e) {
      error = errorText(e)
    }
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

</script>

<Dialog title="Edit {what}" {onclose}>
  <form id="edit-many" onsubmit={save}>
    <div class="field">
      <span>Detail</span>
      <Select wide label="Detail" value={field} options={fields.map((f) => ({ value: f.field, label: f.label }))} onchange={(v) => (field = v)} />
    </div>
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
  </form>
  {#snippet buttons()}
    <button type="button" onclick={onclose}>Cancel</button>
    <button form="edit-many" type="submit" class="primary" disabled={saving || !fields.length}>{saving ? 'Saving…' : 'Save'}</button>
  {/snippet}
</Dialog>

<style>
  form {
    display: flex;
    flex-direction: column;
    gap: var(--s-5);
  }
  .field {
    display: flex;
    flex-direction: column;
    gap: var(--s-2);
  }
  .field > span {
    color: var(--muted);
    font-size: var(--t-2);
  }
  fieldset {
    border: 0;
    padding: 0;
    margin: 0;
    display: flex;
    flex-direction: column;
    gap: var(--s-2);
  }
  .opt {
    display: flex;
    align-items: center;
    gap: var(--s-3);
  }
  .value {
    margin-left: var(--s-7);
  }
  .small {
    font-size: var(--t-2);
    margin: 0;
  }
</style>
