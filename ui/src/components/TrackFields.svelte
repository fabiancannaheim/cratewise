<script lang="ts">
  // The track's details, each with where it comes from (tag / you / another copy …) and
  // an inline editor. Your value wins over the tag and survives rescans (D-035). The
  // music file isn't changed: tag writing comes in a later version.
  import { Check, Pencil, Undo2, X } from '@lucide/svelte'
  import { api, errorText } from '../lib/api'
  import { toast } from '../lib/toast.svelte'
  import { announceEdit, PLACEHOLDER, sourceName, type FieldLayer, type TrackFields } from '../lib/values'

  let { trackId, onchange }: { trackId: number; onchange?: () => void } = $props()

  let data = $state<TrackFields | null>(null)
  let error = $state<string | null>(null)
  let editing = $state<string | null>(null)
  let draft = $state('')
  let copies = $state(true)
  let saving = $state(false)
  let input: HTMLInputElement | undefined = $state()

  async function load(id: number) {
    error = null
    try {
      const d = await api.get<TrackFields>(`/api/tracks/${id}/fields`)
      if (id === trackId) data = d
    } catch (e) {
      if (id === trackId) error = errorText(e)
    }
  }

  $effect(() => {
    editing = null
    load(trackId)
  })

  $effect(() => {
    if (editing) input?.focus()
  })

  const others = $derived(data ? data.copies.length - 1 : 0)

  function start(f: FieldLayer) {
    editing = f.field
    draft = f.shown === null ? '' : String(f.shown)
    copies = true
  }

  async function save(f: FieldLayer, value: string | null) {
    saving = true
    try {
      const r = await api.put<{ tracks: number; copies: number }>('/api/tracks/fields', {
        track_ids: [trackId],
        field: f.field,
        value,
        copies: others > 0 && copies,
      })
      editing = null
      const also = r.copies ? ` (and ${r.copies} other cop${r.copies === 1 ? 'y' : 'ies'})` : ''
      toast(value === null ? `${f.label}: back to the tag${also}.` : `${f.label} saved${also}.`)
      await load(trackId)
      announceEdit()
      onchange?.()
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    } finally {
      saving = false
    }
  }

  function keydown(e: KeyboardEvent, f: FieldLayer) {
    if (e.key === 'Enter') {
      e.preventDefault()
      save(f, draft.trim())
    } else if (e.key === 'Escape') {
      e.preventDefault()
      e.stopPropagation() // don't close the drawer
      editing = null
    }
  }

  function shown(v: string | number | null): string {
    return v === null || v === '' ? '–' : String(v)
  }
</script>

{#if error}
  <p class="error small">{error}</p>
{:else if data}
  <dl class="fields">
    {#each data.fields as f (f.field)}
      <dt id={`fl-${f.field}`}>{f.label}</dt>
      <dd>
        {#if editing === f.field}
          <div class="edit">
            <input
              bind:this={input}
              bind:value={draft}
              aria-labelledby={`fl-${f.field}`}
              placeholder={PLACEHOLDER[f.kind]}
              inputmode={f.kind === 'year' ? 'numeric' : undefined}
              disabled={saving}
              onkeydown={(e) => keydown(e, f)}
            />
            <button class="icon" title="Save (Enter)" aria-label="Save" disabled={saving} onclick={() => save(f, draft.trim())}
              ><Check size={15} /></button
            >
            <button class="icon" title="Cancel (Esc)" aria-label="Cancel" onclick={() => (editing = null)}><X size={15} /></button>
          </div>
          {#if others > 0}
            <label class="copies small"
              ><input type="checkbox" bind:checked={copies} /> Also for the {others} other cop{others === 1 ? 'y' : 'ies'} of this
              song</label
            >
          {/if}
          {#if f.tag !== null && f.tag !== ''}<div class="faint small">Tag: {f.tag}</div>{/if}
        {:else}
          <div class="row">
            <span class={['value', { empty: f.shown === null }]}>{shown(f.shown)}</span>
            {#if f.source !== 'tag'}
              <span
                class={['src', f.source === 'user' ? 'you' : 'found']}
                title={f.inherited ? 'Taken over from a copy you removed' : `Comes from: ${sourceName(f.source)}`}
                >{f.inherited ? 'You · from copy' : sourceName(f.source)}</span
              >
            {:else if f.tag_guessed && f.shown !== null}
              <span class="src guess" title="No tag in the file: guessed from the file name">File name</span>
            {/if}
            <span class="spacer"></span>
            {#if f.user !== null}
              <button class="icon" title={`Back to the tag (${shown(f.tag)})`} aria-label={`${f.label}: back to the tag`} onclick={() => save(f, null)}
                ><Undo2 size={14} /></button
              >
            {/if}
            <button class="icon" title={`Edit ${f.label.toLowerCase()}`} aria-label={`Edit ${f.label.toLowerCase()}`} onclick={() => start(f)}
              ><Pencil size={14} /></button
            >
          </div>
          {#if f.source !== 'tag' && f.tag !== null && f.tag !== '' && String(f.tag) !== String(f.shown)}
            <div class="faint small">Tag says: {f.tag}</div>
          {/if}
        {/if}
      </dd>
    {/each}
  </dl>
  <p class="faint small note">Your changes are saved in Cratewise; the music files stay as they are.</p>
{:else}
  <p class="muted small">Loading…</p>
{/if}

<style>
  .fields {
    display: grid;
    grid-template-columns: 7.5rem 1fr;
    gap: 0.15rem 0.75rem;
    margin: 0;
    align-items: start;
  }
  dt {
    color: var(--muted);
    font-size: 0.85rem;
    padding-top: 0.3rem;
  }
  dd {
    margin: 0;
    min-width: 0;
  }
  .row {
    display: flex;
    align-items: center;
    gap: 0.4rem;
    min-height: 1.9rem;
  }
  .row .icon {
    opacity: 0;
    transition: opacity 0.12s;
  }
  dd:hover .row .icon,
  .row .icon:focus-visible {
    opacity: 1;
  }
  .value {
    overflow-wrap: anywhere;
  }
  .value.empty {
    color: var(--faint);
  }
  .spacer {
    flex: 1;
  }
  .src {
    font-size: 0.7rem;
    padding: 0.05rem 0.4rem;
    border-radius: 999px;
    white-space: nowrap;
    border: 1px solid var(--border);
    color: var(--muted);
  }
  .src.you {
    color: var(--accent);
    border-color: color-mix(in srgb, var(--accent) 45%, transparent);
  }
  .src.guess {
    border-style: dashed;
  }
  .edit {
    display: flex;
    gap: 0.25rem;
    align-items: center;
  }
  .edit input {
    flex: 1;
    min-width: 0;
  }
  .copies {
    display: flex;
    gap: 0.35rem;
    align-items: center;
    margin: 0.3rem 0 0.1rem;
    color: var(--muted);
  }
  .small {
    font-size: 0.8rem;
  }
  .note {
    margin: 0.6rem 0 0;
  }
  @media (hover: none) {
    .row .icon {
      opacity: 1;
    }
  }
</style>
