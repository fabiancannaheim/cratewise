<script lang="ts">
  type Health = { status: string; version: string }

  let health = $state<Health | null>(null)
  let error = $state<string | null>(null)

  async function check() {
    error = null
    try {
      const resp = await fetch('/api/health')
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
      health = (await resp.json()) as Health
    } catch (e) {
      health = null
      error = e instanceof Error ? e.message : String(e)
    }
  }

  check()
</script>

<main>
  <h1>Cratewise</h1>
  <p class="muted">Local music library manager</p>

  <section>
    {#if health}
      <p><span class="dot ok"></span> Server is running · version {health.version}</p>
    {:else if error}
      <p><span class="dot bad"></span> Can't reach the server ({error})</p>
    {:else}
      <p class="muted">Checking server…</p>
    {/if}
    <button onclick={check}>Check again</button>
  </section>
</main>

<style>
  main {
    max-width: 40rem;
    margin: 4rem auto;
    padding: 0 1rem;
  }
  h1 {
    margin-bottom: 0;
    color: var(--accent);
  }
  .muted {
    color: var(--muted);
  }
  section {
    margin-top: 2rem;
    padding: 1rem 1.25rem;
    background: var(--surface);
    border-radius: 8px;
  }
  .dot {
    display: inline-block;
    width: 0.6rem;
    height: 0.6rem;
    border-radius: 50%;
    margin-right: 0.4rem;
  }
  .ok {
    background: var(--ok);
  }
  .bad {
    background: var(--bad);
  }
  button {
    font: inherit;
    padding: 0.35rem 0.9rem;
    border-radius: 6px;
    border: 1px solid var(--muted);
    background: transparent;
    color: var(--text);
    cursor: pointer;
  }
</style>
