<script lang="ts">
  // "Ask AI about missing facts" (M16): says what it asks, what it costs and what leaves
  // the computer before anything is sent. Answers come back as suggestions on Review.
  import { onMount } from 'svelte'
  import { dollars, MAX_TRACKS, type AiEstimate } from '../lib/ai'
  import { api, errorText } from '../lib/api'
  import { href } from '../lib/router.svelte'
  import { toast } from '../lib/toast.svelte'
  import Dialog from './Dialog.svelte'

  let { ids, onclose }: { ids: number[]; onclose: () => void } = $props()

  let est = $state<AiEstimate | null>(null)
  let error = $state('')
  let starting = $state(false)

  const n = $derived(ids.length)
  const what = $derived(`${n.toLocaleString()} song${n === 1 ? '' : 's'}`)
  const left = $derived(est ? Math.max(0, est.limit_usd - est.spent_usd) : 0)
  const ready = $derived(!!est?.enabled && !!est.key)

  onMount(async () => {
    if (n > MAX_TRACKS) {
      error = `Pick at most ${MAX_TRACKS} songs at a time, so the costs stay easy to follow.`
      return
    }
    try {
      est = await api.post<AiEstimate>('/api/ai/estimate', { track_ids: ids })
    } catch (e) {
      error = errorText(e)
    }
  })

  async function start() {
    starting = true
    try {
      await api.post('/api/jobs', { kind: 'ai_facts', params: { track_ids: ids } })
      toast('The AI is looking. What it finds appears under Your ear, with its source.')
      onclose()
    } catch (e) {
      error = errorText(e)
      starting = false
    }
  }
</script>

<Dialog title="Ask AI about {what}" width="30rem" {onclose}>
  {#if error}
    <p class="error" role="alert">{error}</p>
  {:else if !est}
    <p class="muted">Checking what’s missing…</p>
  {:else if !ready}
    <p>
      An AI can search the web for missing labels, catalogue numbers and years. It costs about 2 cents per song and
      needs your own Anthropic key.
    </p>
    <p class="muted small">{est.enabled ? 'The key is still missing.' : 'It’s switched off right now.'}</p>
  {:else if !est.questions}
    <p>Nothing to ask: label, catalogue number and year are there, or were asked before.</p>
  {:else}
    <dl>
      <div><dt>Songs to ask about</dt><dd class="num">{est.questions.toLocaleString()}</dd></div>
      <div><dt>Will cost about</dt><dd class="num big">{dollars(est.typical_usd)}</dd></div>
      <div><dt>Left this month</dt><dd class="num">{dollars(left)} of {dollars(est.limit_usd)}</dd></div>
    </dl>
    {#if est.typical_usd > left}
      <p class="tone-warn small">Your monthly limit is lower than that: Cratewise stops when it’s reached.</p>
    {/if}
    <p class="muted small">
      Sent to Anthropic: artist, title, mix, album, label, year, length and IDs of these songs. Never your audio, file
      names or anything about you. Nothing changes by itself: you accept or reject each answer on Review.
    </p>
  {/if}
  {#snippet buttons()}
    <button type="button" onclick={onclose}>{est && ready && est.questions ? 'Cancel' : 'Close'}</button>
    {#if est && !ready && !error}
      <a class="button primary" href={href('settings', { to: 'ai' })} onclick={onclose}>Open settings</a>
    {:else if est?.questions && !error}
      <button class="primary" disabled={starting || left <= 0} onclick={start}>{starting ? 'Starting…' : `Ask for ${dollars(est.typical_usd)}`}</button>
    {/if}
  {/snippet}
</Dialog>

<style>
  dl {
    margin: 0 0 var(--s-5);
    display: grid;
    gap: var(--s-3);
  }
  dl div {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
  }
  dt {
    color: var(--muted);
  }
  dd {
    margin: 0;
  }
  .big {
    font-size: var(--t-4);
    font-weight: 600;
  }
  p {
    margin: 0 0 var(--s-4);
  }
</style>
