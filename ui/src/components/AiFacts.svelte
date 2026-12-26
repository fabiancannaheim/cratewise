<script lang="ts">
  // Settings → AI fact search (M16): switch, key, monthly limit, what it has cost.
  import { Check, CircleAlert, KeyRound, ShieldCheck, Trash2 } from '@lucide/svelte'
  import { onMount } from 'svelte'
  import { dollars, type AiStatus } from '../lib/ai'
  import { api, errorText } from '../lib/api'
  import { ask } from '../lib/ask.svelte'
  import { whenJobFinishes } from '../lib/jobs.svelte'
  import { route } from '../lib/router.svelte'
  import { toast } from '../lib/toast.svelte'

  let st = $state<AiStatus | null>(null)
  let draft = $state('')
  let limit = $state(2)
  let busy = $state(false)
  let check = $state<{ ok: boolean; text: string } | null>(null)
  let box: HTMLDivElement
  const asked = $derived(st ? st.answers.found + st.answers.uncertain + st.answers.not_found : 0)

  async function load() {
    try {
      st = await api.get<AiStatus>('/api/ai')
      limit = st.limit_usd
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }
  onMount(() => {
    load().then(() => route.params.get('to') === 'ai' && box.closest('section')?.scrollIntoView())
    return whenJobFinishes(load)
  })

  async function change(online: Record<string, unknown>) {
    try {
      await api.put('/api/settings', { online })
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
    await load()
  }
  async function saveKey() {
    const value = draft.trim()
    if (!value || busy) return
    busy = true
    check = null
    try {
      await api.put('/api/online/keys/anthropic', { value })
      draft = ''
      await load()
      await checkKey()
    } catch (e) {
      check = { ok: false, text: `Not saved: ${errorText(e)}` }
    } finally {
      busy = false
    }
  }
  async function checkKey() {
    try {
      check = { ok: true, text: (await api.post<{ message: string }>('/api/ai/check', {})).message }
    } catch (e) {
      check = { ok: false, text: errorText(e) }
    }
  }
  async function removeKey() {
    if (!(await ask({ title: 'Remove this key?', text: 'It is deleted from your system’s password store. You can enter it again later.', action: 'Remove key', danger: true }))) return
    try {
      await api.del('/api/online/keys/anthropic')
      check = null
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
    await load()
  }
  async function forget() {
    if (!(await ask({ title: 'Remove the AI’s suggestions?', text: 'Open suggestions disappear, and the same questions can be asked (and paid for) again. What you accepted stays.', action: 'Remove' }))) return
    try {
      st = await api.del<AiStatus>('/api/ai')
    } catch (e) {
      toast(errorText(e), { tone: 'error' })
    }
  }
</script>

<div bind:this={box}>
  <p class="muted">
    For tracks the free databases don’t know: an AI searches the web for the label, catalogue number and year. It only
    runs for tracks you select in the library (right-click → Ask AI), and every answer waits for your yes on Review.
  </p>
  {#if st}
    <label class="service">
      <input type="checkbox" class="switch" checked={st.enabled} onchange={(e) => change({ anthropic: (e.target as HTMLInputElement).checked })} />
      <strong>Allow asking the AI</strong>
    </label>
    {#if st.enabled}
      <div class="grid">
        <label for="ai-key">Anthropic API key</label>
        <div>
          {#if st.key === 'env'}
            <span class="tone-ok"><Check size={13} /> set by an environment variable</span>
          {:else}
            <div class="row">
              <input id="ai-key" type="password" autocomplete="off" spellcheck="false" bind:value={draft}
                placeholder={st.key ? '•••••••• saved (paste to replace)' : 'paste the key'}
                onkeydown={(e) => e.key === 'Enter' && saveKey()} />
              <button class="small" disabled={!draft.trim() || busy} onclick={saveKey}><KeyRound size={13} /> Save</button>
              {#if st.key}<button class="small" onclick={removeKey} aria-label="Remove Anthropic API key"><Trash2 size={13} /></button>{/if}
            </div>
          {/if}
          <div class="row small">
            {#if st.key}<button class="small" onclick={checkKey}><ShieldCheck size={13} /> Check key</button>{/if}
            {#if check}<span class={check.ok ? 'tone-ok' : 'tone-bad'} role="status">
              {#if check.ok}<Check size={13} />{:else}<CircleAlert size={13} />{/if} {check.text}</span>{/if}
          </div>
          <p class="small muted">
            From your own Anthropic account: <a href="https://platform.claude.com/settings/keys" target="_blank" rel="noreferrer">create a key</a>
            and add a few dollars of credit. It’s kept in your system’s password store. A Claude subscription is billed separately.
          </p>
        </div>
        <label for="ai-limit">Most it may cost per month</label>
        <div>
          <div class="row"><span>$</span><input id="ai-limit" class="limit num" type="number" min="0" max="1000" step="1" bind:value={limit}
            onchange={() => change({ ai_monthly_usd: Math.round(Number(limit) || 0) })} /></div>
          <p class="small muted">{dollars(st.spent_usd)} used this month. One track costs about 2 cents. You see the price before each run.</p>
        </div>
      </div>
    {/if}
    {#if asked}
      <div class="row">
        <span class="muted">{asked.toLocaleString()} facts asked: {(st.answers.found + st.answers.uncertain).toLocaleString()} with an answer, {st.answers.not_found.toLocaleString()} not found.</span>
        <button class="small" onclick={forget}><Trash2 size={13} /> Remove suggestions</button>
      </div>
    {/if}
  {/if}
</div>

<style>
  p {
    margin: 0 0 var(--s-5);
    max-width: 68ch;
  }
  .service {
    display: inline-flex;
    gap: var(--s-3);
    align-items: center;
    margin-bottom: var(--s-5);
  }
  .grid {
    display: grid;
    grid-template-columns: 200px 1fr;
    gap: var(--s-4) var(--s-5);
    align-items: baseline;
  }
  .grid p {
    margin: var(--s-2) 0 0;
  }
  .row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--s-3);
    margin-bottom: var(--s-2);
  }
  .row span {
    display: inline-flex;
    gap: var(--s-2);
    align-items: center;
  }
  #ai-key {
    flex: 1;
    max-width: 24rem;
  }
  .limit {
    width: 6rem;
  }
  p a {
    text-decoration: underline;
  }
  @media (max-width: 700px) {
    .grid {
      grid-template-columns: 1fr;
    }
  }
</style>
