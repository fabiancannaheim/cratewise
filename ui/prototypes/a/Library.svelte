<script lang="ts">
  // A: a sentence for the filter, a calm list, and the song you are on opens where it stands.
  import { ListPlus, Pause, Play, Search, ChevronDown } from '@lucide/svelte'
  import { slide } from 'svelte/transition'
  import KeyChip from '../../src/components/KeyChip.svelte'
  import EnergyMeter from '../../src/components/EnergyMeter.svelte'
  import Cover from '../kit/Cover.svelte'
  import Facts from '../kit/Facts.svelte'
  import Wave from '../kit/Wave.svelte'
  import { feel, library, load, mixes, ms, name, opts, player, skipBy, toggle, typing, type Song } from '../kit/state.svelte'
  let find = $state('')
  let genre = $state('any genre'), tempo = $state('any tempo'), mood = $state('any energy'), key = $state('any key')
  let menu = $state<string | null>(null)
  let cur = $state(2)
  let open = $state<number | null>(2)
  let top = $state(0), height = $state(700)
  let box: HTMLElement
  const GENRES = [...new Set(library.map((s) => s.genre).filter(Boolean))].sort()
  const CHOICES = $derived<Record<string, string[]>>({ genre: ['any genre', ...GENRES], tempo: ['any tempo', 'around 100 BPM', 'around 110 BPM', 'around 120 BPM', 'around 125 BPM', 'around 130 BPM'], mood: ['any energy', 'Calm', 'Easy', 'Driving', 'Intense'], key: ['any key', ...(player.song ? [`mixing with ${player.song.key}`] : []), '8A', '9A', '1A', '6A', '5B', '8B'] })
  const values = $derived<Record<string, string>>({ genre, tempo, mood, key })
  function choose(k: string, v: string) {
    if (k === 'genre') genre = v
    else if (k === 'tempo') tempo = v
    else if (k === 'mood') mood = v
    else key = v
    menu = null
    cur = 0
    open = null
    box.scrollTop = 0
  }
  const rows = $derived.by(() => {
    const f = find.trim().toLowerCase(), b = parseInt(tempo.replace(/\D/g, '')), mix = key.startsWith('mixing') ? new Set(mixes(player.song!, 500).map((s) => s.key)) : null
    return library.filter((s) => (genre.startsWith('any') || s.genre === genre) && (!b || Math.abs(s.bpm - b) <= 5) && (mood.startsWith('any') || feel(s.energy) === mood) && (key.startsWith('any') || (mix ? mix.has(s.key) : s.key === key)) && (!f || `${s.artist} ${s.title} ${s.mix ?? ''} ${s.label ?? ''}`.toLowerCase().includes(f)))
  })
  const ROW = $derived({ comfortable: 60, cozy: 46, compact: 34 }[opts.density]!)
  const OPEN = $derived({ comfortable: 252, cozy: 232, compact: 220 }[opts.density]!)
  const y = (i: number) => i * ROW + (open !== null && i > open ? OPEN - ROW : 0)
  const first = $derived(Math.max(0, Math.floor((top - OPEN) / ROW)))
  const seen = $derived(rows.slice(first, first + Math.ceil((height + 2 * OPEN) / ROW)).map((s, k) => ({ s, i: first + k })))
  function go(i: number) {
    cur = Math.max(0, Math.min(rows.length - 1, i))
    if (open !== null) open = cur
    const a = y(cur), h = open === cur ? OPEN : ROW
    if (a < box.scrollTop) box.scrollTop = a
    else if (a + h > box.scrollTop + height) box.scrollTop = a + h - height
    if (player.playing) load(rows[cur])
  }
  function keys(e: KeyboardEvent) {
    if (e.key === 'Escape') return void ((menu = null), (e.target as HTMLElement).blur?.())
    if (typing(e) || menu) return
    if (e.key === 'ArrowDown') go(cur + 1)
    else if (e.key === 'ArrowUp') go(cur - 1)
    else if (e.key === 'ArrowRight') skipBy(10)
    else if (e.key === 'ArrowLeft') skipBy(-10)
    else if (e.key === ' ') toggle(rows[cur])
    else if (e.key === 'Enter' && !(e.target instanceof HTMLButtonElement)) open = open === cur ? null : cur
    else if (e.key === '/') document.querySelector<HTMLInputElement>('#find')?.focus()
    else return
    e.preventDefault()
  }
  const isOn = (s: Song) => player.playing && player.song?.id === s.id
</script>

<svelte:window onkeydown={keys} />
<div class="page0">
  <header>
    <p class="say">Show me
      {#each ['genre', 'tempo', 'mood', 'key'] as k (k)}
        <span class="slot"><button class={['bare', 'word', { set: !values[k].startsWith('any') }]} aria-expanded={menu === k} onclick={() => (menu = menu === k ? null : k)}>{values[k]}<ChevronDown size={18} /></button>{k !== 'key' ? ',' : ''}
          {#if menu === k}<div class="menu float" role="listbox">{#each CHOICES[k] as v (v)}<button role="option" aria-selected={values[k] === v} class="ghost" onclick={() => choose(k, v)}>{v}</button>{/each}</div>{/if}</span>
      {/each}
    </p>
    <div class="bar"><label class="find"><Search size={18} /><input id="find" type="search" placeholder="Search artist, title, label" bind:value={find} /><kbd>/</kbd></label><span class="sec num">{rows.length.toLocaleString('en')} songs</span></div>
  </header>
  <div class="rows" bind:this={box} bind:clientHeight={height} onscroll={() => (top = box.scrollTop)} role="grid" aria-rowcount={rows.length} aria-label="Songs" tabindex="0">
    <div style:height="{y(rows.length)}px"></div>
    {#each seen as { s, i } (s.id)}
      <!-- svelte-ignore a11y_click_events_have_key_events -->
      <div class={{ row: true, cur: i === cur, open: i === open }} style:top="{y(i)}px" style:height="{i === open ? OPEN : ROW}px" role="row" tabindex="-1" aria-rowindex={i + 1} onclick={() => ((cur = i), (open = open === i ? null : i))}>
        {#if i === open}
          <div class="big" role="gridcell">
            <button class="cov" aria-label="Listen to {s.title}" onclick={(e) => (e.stopPropagation(), toggle(s))}><Cover song={s} size="{OPEN - 36}px" /><span class="disc">{#if isOn(s)}<Pause size={26} fill="currentColor" strokeWidth={0} />{:else}<Play size={26} fill="currentColor" strokeWidth={0} />{/if}</span></button>
            <div class="mid"><div class="clip"><strong class="t">{name(s)}</strong></div><div class="sec clip">{s.artist}{s.label ? `, ${s.label}` : ''}{s.year ? `, ${s.year}` : ''}</div><div class="w"><Wave song={s} height={opts.density === 'comfortable' ? 72 : 64} /></div><Facts song={s} /></div>
            <div class="side"><span class="sec">Mixes well with</span>{#each mixes(s, 3) as m (m.id)}<button class="bare mix" onclick={(e) => (e.stopPropagation(), toggle(m))}><Cover song={m} size="32px" radius={4} /><span class="clip">{m.title}<br /><span class="cap num">{Math.round(m.bpm)} BPM, {m.key}</span></span></button>{:else}<span class="cap">Nothing close in tempo and key</span>{/each}
              <button class="add" onclick={(e) => e.stopPropagation()}><ListPlus size={16} /> Add to playlist</button></div>
          </div>
        {:else}
          <button class="thumb" tabindex="-1" aria-label="Listen to {s.title}" onclick={(e) => (e.stopPropagation(), (cur = i), toggle(s))}><Cover song={s} size="{ROW - 14}px" radius={4} /><span class="ov">{#if isOn(s)}<Pause size={16} fill="currentColor" strokeWidth={0} />{:else}<Play size={16} fill="currentColor" strokeWidth={0} />{/if}</span></button>
          <div class={['nm', { inline: opts.density === 'compact' }]} role="gridcell"><strong class="clip">{name(s)}</strong><span class="sec clip">{s.artist}</span></div>
          <span class="wv" role="gridcell"><Wave song={s} height={Math.min(34, ROW - 16)} click={false} /></span>
          <span class="num bpm" role="gridcell">{Math.round(s.bpm)}</span><span class="k" role="gridcell"><KeyChip code={s.key} /></span><span class="en" role="gridcell"><EnergyMeter value={s.energy} /></span>
          <span class="sec g clip" role="gridcell">{s.genre}</span>
          <span class="hov"><button class="round ghost" aria-label="Add to playlist" title="Add to playlist" onclick={(e) => e.stopPropagation()}><ListPlus size={18} /></button></span>
        {/if}
      </div>
    {:else}<div class="none"><h2>No song fits that</h2><p class="sec">Loosen one of the words above.</p></div>{/each}
  </div>
</div>

<style>
  .page0 { height: 100%; display: flex; flex-direction: column; max-width: 1480px; margin: 0 auto; padding: 6px 28px 0; }
  .say { font-size: var(--f-5); color: var(--muted); line-height: 1.5; }
  .slot { position: relative; margin-right: 6px; }
  :global(.app) .word, .word { display: inline-flex; font-size: var(--f-5) !important; color: var(--text); font-weight: 600; gap: 3px; border-bottom: 2px solid var(--border-strong); border-radius: 0; }
  .word:hover { background: none !important; border-color: var(--text); }
  .word.set { border-color: var(--accent); }
  .menu { position: absolute; left: 0; top: 36px; z-index: 5; min-width: 210px; max-height: 380px; overflow: auto; padding: 6px; display: grid; }
  .menu button { justify-content: flex-start; font-size: var(--f-3); color: var(--text); }
  .menu [aria-selected='true'] { background: var(--accent-row); }
  .bar { display: flex; align-items: center; gap: 18px; margin: 14px 0; }
  .find { position: relative; display: flex; align-items: center; width: 380px; color: var(--faint); }
  .find :global(svg) { position: absolute; left: 12px; }
  .find input { width: 100%; padding-left: 38px; }
  .find kbd { position: absolute; right: 9px; }
  .rows { flex: 1; position: relative; overflow: auto; border-top: 1px solid var(--border); outline-offset: -2px; }
  .row { position: absolute; left: 0; right: 0; display: flex; align-items: center; gap: var(--gap); padding: 0 12px; border-radius: 8px; cursor: default; }
  .row:hover { background: var(--surface); }
  .row.cur { background: var(--surface-2); }
  .row.open { background: var(--surface-2); padding: 18px; }
  .thumb { position: relative; min-height: 0 !important; padding: 0 !important; background: none; }
  .ov { position: absolute; inset: 0; display: grid; place-items: center; background: rgb(0 0 0 / 0.6); color: #fff; border-radius: 4px; opacity: 0; }
  .row:hover .ov, .row.cur .ov, .thumb:focus-visible .ov { opacity: 1; }
  .nm { flex: 1 1 320px; min-width: 0; display: grid; line-height: 1.3; }
  .nm strong { font-weight: 600; font-size: var(--f-3); }
  .nm.inline { display: flex; gap: 12px; align-items: baseline; }
  .nm.inline strong { flex: 0 1 auto; }
  .wv { width: 200px; flex: none; }
  .bpm { width: 44px; text-align: right; }
  .k { width: 52px; } .en { width: 34px; } .g { width: 170px; flex: none; }
  .hov { width: var(--hit); opacity: 0; } .row:hover .hov, .row.cur .hov, .hov:focus-within { opacity: 1; }
  .big { display: grid; grid-template-columns: auto 1fr 230px; gap: 28px; width: 100%; height: 100%; }
  .cov { position: relative; padding: 0 !important; min-height: 0; background: none; height: fit-content; }
  .disc { position: absolute; inset: 0; margin: auto; width: 60px; height: 60px; display: grid; place-items: center; border-radius: 50%; background: rgb(0 0 0 / 0.62); color: #fff; }
  .mid { min-width: 0; display: flex; flex-direction: column; gap: 4px; }
  .t { font-size: var(--f-5); } .w { margin: 8px 0; }
  .side { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
  .mix { display: flex !important; gap: 10px; font-weight: 400; line-height: 1.25; }
  .mix:hover { background: none !important; text-decoration: underline; }
  .add { margin-top: auto; }
  .none { padding: 80px; text-align: center; }
  @media (max-width: 1340px) { .wv { width: 150px; } .g { width: 140px; } }
</style>
