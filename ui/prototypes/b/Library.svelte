<script lang="ts">
  // B: record crates. Flip through covers with the arrow keys; the record in front plays on top.
  import { ListPlus, Pause, Play, Search, SkipBack, SkipForward } from '@lucide/svelte'
  import KeyChip from '../../src/components/KeyChip.svelte'
  import Cover from '../kit/Cover.svelte'
  import Facts from '../kit/Facts.svelte'
  import Wave from '../kit/Wave.svelte'
  import { feel, library, load, name, opts, player, toggle, typing, type Song } from '../kit/state.svelte'
  const SORTS = {
    genre: ['Genre', (s: Song) => s.genre || 'No genre'],
    energy: ['Energy', (s: Song) => feel(s.energy)],
    tempo: ['Tempo', (s: Song) => `${Math.floor(s.bpm / 5) * 5}–${Math.floor(s.bpm / 5) * 5 + 4} BPM`],
    years: ['Years', (s: Song) => (s.year ? `${Math.floor(s.year / 5) * 5}–${Math.floor(s.year / 5) * 5 + 4}` : 'No year')],
  } as const
  let by = $state<keyof typeof SORTS>('genre')
  let find = $state('')
  let c = $state(0), r = $state(3)
  let wide = $state(1200)
  let top = $state(0), tall = $state(600)
  let box: HTMLElement
  const crates = $derived.by(() => {
    const f = find.trim().toLowerCase(), m = new Map<string, Song[]>()
    for (const s of library) {
      if (f && !`${s.artist} ${s.title} ${s.label ?? ''}`.toLowerCase().includes(f)) continue
      const k = SORTS[by][1](s)
      ;(m.get(k) ?? m.set(k, []).get(k)!).push(s)
    }
    const e = [...m.entries()].map(([k, songs]) => ({ k, songs: songs.toSorted((a, b) => (a.id * 7919) % 5003 - (b.id * 7919) % 5003) }))
    return by === 'genre' ? e.toSorted((a, b) => b.songs.length - a.songs.length) : by === 'energy' ? e.toSorted((a, b) => a.songs[0].energy - b.songs[0].energy) : e.toSorted((a, b) => a.k.localeCompare(b.k, 'en', { numeric: true }))
  })
  const SIZE = $derived({ comfortable: 156, cozy: 124, compact: 96 }[opts.density]!)
  const H = $derived(SIZE + { comfortable: 108, cozy: 96, compact: 82 }[opts.density]!)
  const front = $derived(crates[c]?.songs[r] ?? crates[0]?.songs[0])
  const per = $derived(Math.max(1, Math.floor((wide - 60) / (SIZE + 18))))
  // The crate that is in use shows the part around its front record.
  const from = (i: number, n: number) => (i !== c ? 0 : Math.max(0, Math.min(n - per, r - Math.floor(per / 2))))
  function go(nc: number, nr: number) {
    if (!crates.length) return
    c = Math.max(0, Math.min(crates.length - 1, nc))
    r = Math.max(0, Math.min(crates[c].songs.length - 1, nr))
    if (c * H < box.scrollTop) box.scrollTop = c * H
    else if ((c + 1) * H > box.scrollTop + tall) box.scrollTop = (c + 1) * H - tall
    if (player.playing) load(crates[c].songs[r])
  }
  function keys(e: KeyboardEvent) {
    if (e.key === 'Escape') return (e.target as HTMLElement).blur?.()
    if (typing(e)) return
    if (e.key === 'ArrowRight') go(c, r + 1)
    else if (e.key === 'ArrowLeft') go(c, r - 1)
    else if (e.key === 'ArrowDown') go(c + 1, 0)
    else if (e.key === 'ArrowUp') go(c - 1, 0)
    else if (e.key === ' ') front && toggle(front)
    else if (e.key === '/') document.querySelector<HTMLInputElement>('#findb')?.focus()
    else return
    e.preventDefault()
  }
  const on = $derived(!!front && player.playing && player.song?.id === front.id)
</script>

<svelte:window onkeydown={keys} />
<div class="pg">
  {#if front}
    <section class="stage" aria-label="In front">
      <button class="cov" aria-label={on ? 'Pause' : `Listen to ${front.title}`} onclick={() => toggle(front)}><Cover song={front} radius={8} /></button>
      <div class="info">
        <div class="tt"><h1>{name(front)}</h1><p class="ar clip">{front.artist}{front.label ? `, ${front.label}` : ''}{front.year ? ` ${front.year}` : ''}</p></div>
        <Wave song={front} height={opts.density === 'comfortable' ? 88 : 68} />
        <div class="ctl"><button class="round ghost" aria-label="Previous" onclick={() => go(c, r - 1)}><SkipBack size={18} fill="currentColor" /></button><button class="primary round pl" aria-label={on ? 'Pause' : 'Play'} onclick={() => toggle(front)}>{#if on}<Pause size={22} fill="currentColor" strokeWidth={0} />{:else}<Play size={22} fill="currentColor" strokeWidth={0} />{/if}</button><button class="round ghost" aria-label="Next" onclick={() => go(c, r + 1)}><SkipForward size={18} fill="currentColor" /></button><Facts song={front} big /><span class="grow"></span><button><ListPlus size={18} /> Add to playlist</button></div>
      </div>
    </section>
  {/if}
  <div class="bar">
    <span class="sec">Crates by</span>
    <div class="seg" role="group" aria-label="Crates by">{#each Object.entries(SORTS) as [k, [label]] (k)}<button aria-pressed={by === k} onclick={() => ((by = k as 'genre'), (c = 0), (r = 0), (box.scrollTop = 0))}>{label}</button>{/each}</div>
    <span class="grow"></span>
    <label class="find"><Search size={18} /><input id="findb" type="search" placeholder="Search" aria-label="Search" bind:value={find} oninput={() => ((c = 0), (r = 0))} /><kbd>/</kbd></label>
  </div>
  <div class="crates" bind:this={box} bind:clientWidth={wide} bind:clientHeight={tall} onscroll={() => (top = box.scrollTop)}>
    <div style:height="{crates.length * H}px"></div>
    {#each crates as x, i (x.k)}
      {#if (i + 1) * H > top - 200 && i * H < top + tall + 200}
        {@const f = from(i, x.songs.length)}
        <section class={{ crate: true, now: i === c }} style:top="{i * H}px" style:height="{H}px" aria-label={x.k}>
          <h3>{x.k} <span class="sec num">{x.songs.length.toLocaleString('en')}</span></h3>
          <div class="recs">
            {#each x.songs.slice(f, f + per + 1) as s, k (s.id)}
              <button class={{ rec: true, front: s.id === front?.id }} style:width="{SIZE}px" tabindex={i === c && f + k === r ? 0 : -1} aria-label="{s.title} by {s.artist}" onclick={() => { const same = i === c && f + k === r; go(i, f + k); if (same || !player.playing) toggle(s) }}>
                <span class="c"><Cover song={s} radius={5} /><span class="go"><Play size={24} fill="currentColor" strokeWidth={0} /></span></span>
                <strong class="clip">{s.title}</strong><span class="l"><span class="cap clip">{s.artist}</span><span class="cap num">{Math.round(s.bpm)}</span><KeyChip code={s.key} size="sm" /></span>
              </button>
            {/each}
          </div>
        </section>
      {/if}
    {:else}<div class="none"><h2>No record like that</h2><p class="sec">Try fewer letters.</p></div>{/each}
  </div>
</div>

<style>
  .pg { height: 100%; display: flex; flex-direction: column; padding: 24px 0 0 32px; }
  .stage { display: grid; grid-template-columns: auto 1fr; gap: 32px; padding-right: 32px; }
  .cov { width: min(30vh, 268px); height: auto; padding: 0 !important; background: none; }
  .info { min-width: 0; display: flex; flex-direction: column; justify-content: space-between; gap: 8px; }
  h1 { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; line-height: 1.25; }
  .ar { font-size: var(--f-4); color: var(--muted); }
  .ctl { display: flex; align-items: center; gap: 10px; }
  :global(.app) .pl, .pl { width: 48px !important; height: 48px !important; margin: 0 2px; }
  .ctl :global(.facts) { margin-left: 14px; }
  .bar { display: flex; align-items: center; gap: 12px; padding: 22px 32px 12px 0; }
  .find { position: relative; display: flex; align-items: center; color: var(--faint); width: 260px; }
  .find :global(svg) { position: absolute; left: 11px; } .find input { width: 100%; padding-left: 36px; } .find kbd { position: absolute; right: 9px; }
  .crates { flex: 1; min-height: 0; position: relative; overflow: hidden auto; }
  .crate { position: absolute; left: 0; right: 0; }
  h3 { font-size: var(--f-4); color: var(--muted); margin: 0 0 10px !important; font-weight: 600; }
  .now h3 { color: var(--text); }
  .recs { display: flex; gap: 18px; padding: 3px; overflow: hidden; }
  :global(.app) .rec, .rec { flex: none; display: block; padding: 0; background: none !important; text-align: left; font-weight: 400; min-width: 0; }
  .c { position: relative; display: block; margin-bottom: 8px; border-radius: 5px; transition: transform var(--fast) var(--ease); }
  .front .c { box-shadow: 0 0 0 3px var(--accent); }
  .go { position: absolute; inset: 0; display: grid; place-items: center; background: rgb(0 0 0 / 0.5); color: #fff; border-radius: 5px; opacity: 0; } .rec:hover .go { opacity: 1; }
  .rec strong { display: block; font-size: var(--f-2); font-weight: 600; }
  .l { display: flex; gap: 7px; align-items: baseline; font-size: var(--f-1); } .l .clip { flex: 1; }
  .none { padding: 60px 0; }
</style>
