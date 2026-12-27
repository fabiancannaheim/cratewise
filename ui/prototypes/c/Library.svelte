<script lang="ts">
  // C: a list and a listening panel that always shows the song you are on.
  import { ListPlus, Pause, Play, Search, SkipBack, SkipForward, X } from '@lucide/svelte'
  import EnergyMeter from '../../src/components/EnergyMeter.svelte'
  import KeyChip from '../../src/components/KeyChip.svelte'
  import Cover from '../kit/Cover.svelte'
  import Wave from '../kit/Wave.svelte'
  import { feel, library, load, mixes, name, opts, player, skipBy, time, toggle, typing, type Song } from '../kit/state.svelte'
  let find = $state(''), cur = $state(4), top = $state(0), height = $state(600), ask = $state<string | null>(null), sort = $state<'artist' | 'bpm' | 'energy'>('artist')
  let mixWith = $state<Song | null>(null)
  let box: HTMLElement
  const ASKS: [string, string, (s: Song) => boolean][] = [
    ['warm', 'Warm-up', (s) => s.energy < 0.4 && s.bpm < 122], ['peak', 'Peak time', (s) => s.energy > 0.75 && s.bpm > 120],
    ['new', 'New releases', (s) => (s.year ?? 0) >= 2024], ['old', 'Older than 10 years', (s) => !!s.year && s.year < 2016],
    ['genre', 'Without a genre', (s) => !s.genre], ['bad', 'Needs a better copy', (s) => !!s.quality && s.quality !== 'ok'],
  ]
  const rows = $derived.by(() => {
    const f = find.trim().toLowerCase(), a = ASKS.find((x) => x[0] === ask)
    const near = mixWith ? new Set(library.filter((s) => Math.abs(s.bpm / mixWith!.bpm - 1) < 0.03 && mixes(mixWith!, 99).some((m) => m.key === s.key)).map((s) => s.id)) : null
    return library.filter((s) => (!a || a[2](s)) && (!near || near.has(s.id)) && (!f || `${s.artist} ${s.title} ${s.label ?? ''}`.toLowerCase().includes(f))).toSorted((x, y) => (sort === 'artist' ? x.artist.localeCompare(y.artist) : x[sort] - y[sort]))
  })
  const ROW = $derived({ comfortable: 52, cozy: 42, compact: 32 }[opts.density]!)
  const first = $derived(Math.max(0, Math.floor(top / ROW) - 8))
  const seen = $derived(rows.slice(first, first + Math.ceil(height / ROW) + 16).map((s, k) => ({ s, i: first + k })))
  const s0 = $derived(rows[Math.min(cur, rows.length - 1)])
  function go(i: number) {
    cur = Math.max(0, Math.min(rows.length - 1, i))
    if (cur * ROW < box.scrollTop) box.scrollTop = cur * ROW
    else if ((cur + 1) * ROW > box.scrollTop + height) box.scrollTop = (cur + 1) * ROW - height
    if (player.playing) load(rows[cur])
  }
  function start(f: () => void) { f(); cur = 0; box.scrollTop = 0 }
  function keys(e: KeyboardEvent) {
    if (e.key === 'Escape') return (e.target as HTMLElement).blur?.()
    if (typing(e)) return
    if (e.key === 'ArrowDown') go(cur + 1); else if (e.key === 'ArrowUp') go(cur - 1); else if (e.key === 'ArrowRight') skipBy(10); else if (e.key === 'ArrowLeft') skipBy(-10)
    else if (e.key === ' ') s0 && toggle(s0); else if (e.key === '/') document.querySelector<HTMLInputElement>('#findc')?.focus(); else return
    e.preventDefault()
  }
  const isOn = (s: Song) => player.playing && player.song?.id === s.id
</script>

<svelte:window onkeydown={keys} />
<div class="desk">
  <section class="list">
    <div class="bar"><label class="find"><Search size={18} /><input id="findc" type="search" placeholder="Search your music" aria-label="Search" bind:value={find} oninput={() => start(() => {})} /><kbd>/</kbd></label><span class="sec num">{rows.length.toLocaleString('en')} songs</span></div>
    <div class="asks">{#if mixWith}<button class="on" onclick={() => start(() => (mixWith = null))}>Mixes with {mixWith.title} <X size={15} /></button>{/if}{#each ASKS as [k, l] (k)}<button class={{ on: ask === k }} aria-pressed={ask === k} onclick={() => start(() => (ask = ask === k ? null : k))}>{l}{#if ask === k}<X size={15} />{/if}</button>{/each}</div>
    <div class="row head sec"><span class="th"></span><button class="bare nm" onclick={() => start(() => (sort = 'artist'))}>Song{sort === 'artist' ? ' ↓' : ''}</button><button class="bare n" onclick={() => start(() => (sort = 'bpm'))}>BPM{sort === 'bpm' ? ' ↓' : ''}</button><span class="k">Key</span><button class="bare e" onclick={() => start(() => (sort = 'energy'))}>Energy{sort === 'energy' ? ' ↓' : ''}</button><span class="g">Genre</span><span class="n">Length</span></div>
    <div class="rows" bind:this={box} bind:clientHeight={height} onscroll={() => (top = box.scrollTop)} role="grid" aria-label="Songs" aria-rowcount={rows.length} tabindex="0">
      <div style:height="{rows.length * ROW}px"></div>
      {#each seen as { s, i } (s.id)}
        <!-- svelte-ignore a11y_click_events_have_key_events -->
        <div class={{ row: true, cur: i === cur }} style:top="{i * ROW}px" style:height="{ROW}px" role="row" tabindex="-1" aria-rowindex={i + 1} onclick={() => go(i)} ondblclick={() => toggle(s)}>
          <button class="th" tabindex="-1" aria-label="Listen to {s.title}" onclick={(e) => (e.stopPropagation(), (cur = i), toggle(s))}><Cover song={s} size="calc(var(--row) - 12px)" radius={4} /><span class="ov">{#if isOn(s)}<Pause size={16} fill="currentColor" strokeWidth={0} />{:else}<Play size={16} fill="currentColor" strokeWidth={0} />{/if}</span></button>
          <span class={['nm', { inline: opts.density === 'compact' }]} role="gridcell"><b class="clip">{name(s)}</b><span class="sec clip">{s.artist}</span></span><span class="n num" role="gridcell">{Math.round(s.bpm)}</span><span class="k" role="gridcell"><KeyChip code={s.key} /></span><span class="e" role="gridcell"><EnergyMeter value={s.energy} /></span><span class="g sec clip" role="gridcell">{s.genre}</span><span class="n num sec" role="gridcell">{time(s.dur)}</span>
        </div>
      {:else}<div class="none"><h2>Nothing matches</h2><p class="sec">Clear a question above or search for less.</p></div>{/each}
    </div>
  </section>
  {#if s0}<aside aria-label="Listening">
    <Cover song={s0} radius={8} />
    <div><h2>{name(s0)}</h2><p class="ar">{s0.artist}</p></div>
    <Wave song={s0} height={72} />
    <div class="ctl"><button class="round ghost" aria-label="Previous" onclick={() => go(cur - 1)}><SkipBack size={18} fill="currentColor" /></button><button class="primary round pl" aria-label={isOn(s0) ? 'Pause' : 'Play'} onclick={() => toggle(s0)}>{#if isOn(s0)}<Pause size={22} fill="currentColor" strokeWidth={0} />{:else}<Play size={22} fill="currentColor" strokeWidth={0} />{/if}</button><button class="round ghost" aria-label="Next" onclick={() => go(cur + 1)}><SkipForward size={18} fill="currentColor" /></button><span class="grow"></span><button><ListPlus size={18} /> Add</button></div>
    <dl><div><dt>BPM</dt><dd class="num">{Math.round(s0.bpm * 10) / 10}</dd></div><div><dt>Key</dt><dd><KeyChip code={s0.key} /></dd></div><div><dt>Energy</dt><dd>{feel(s0.energy)}</dd></div></dl>
    <p class="sec">{[s0.genre, s0.label, s0.year].filter(Boolean).join(', ')}<br />{s0.ext.toUpperCase()}{s0.lossless ? ', lossless' : s0.kbps ? ` ${s0.kbps}` : ''}, {s0.quality === 'ok' ? 'sounds as good as it should' : 'worth a better copy'}</p>
    <div class="mx"><div class="mh"><b>Mixes well with</b><button class="link" onclick={() => start(() => (mixWith = s0))}>Show all</button></div>{#each mixes(s0, 3) as m (m.id)}<button class="bare mix" onclick={() => toggle(m)}><Cover song={m} size="40px" radius={4} /><span class="clip">{m.title}<br /><span class="sec num">{Math.round(m.bpm)} BPM, {m.key}</span></span></button>{:else}<span class="sec">Nothing close in tempo and key</span>{/each}</div>
  </aside>{/if}
</div>

<style>
  .desk { height: 100%; display: grid; grid-template-columns: minmax(0, 1fr) clamp(320px, 25vw, 400px); }
  .list { display: flex; flex-direction: column; min-width: 0; min-height: 0; padding: 18px 12px 0 20px; }
  .bar { display: flex; align-items: center; gap: 18px; } .find { position: relative; display: flex; align-items: center; flex: 1; max-width: 520px; color: var(--faint); } .find :global(svg) { position: absolute; left: 12px; } .find input { width: 100%; padding-left: 38px; font-size: var(--f-3) !important; min-height: 42px !important; } .find kbd { position: absolute; right: 10px; }
  .asks { display: flex; flex-wrap: wrap; gap: 8px; margin: 14px 0 10px; } .asks button { border-radius: 99px; background: none; box-shadow: inset 0 0 0 1px var(--border-strong); color: var(--muted); } .asks .on { background: var(--accent-row); color: var(--text); box-shadow: inset 0 0 0 1px var(--accent); }
  .rows { flex: 1; min-height: 0; position: relative; overflow: hidden auto; outline-offset: -2px; }
  .row { position: absolute; left: 0; right: 0; display: flex; align-items: center; gap: var(--gap); padding: 0 12px; border-radius: 6px; cursor: default; } .row.head { position: static; padding-bottom: 6px; border-bottom: 1px solid var(--border); border-radius: 0; } .head .bare { color: inherit; font-weight: 400; }
  .rows .row:hover { background: var(--surface); } .rows .row.cur { background: var(--accent-row); }
  .th { position: relative; width: calc(var(--row) - 12px); flex: none; min-height: 0 !important; padding: 0 !important; background: none; } .ov { position: absolute; inset: 0; display: grid; place-items: center; background: rgb(0 0 0 / 0.6); color: #fff; border-radius: 4px; opacity: 0; } .row:hover .ov, .cur .ov { opacity: 1; }
  .nm { flex: 1; min-width: 0; display: grid; line-height: 1.3; } .nm b { font-weight: 600; } .nm.inline { display: flex; gap: 12px; align-items: baseline; }
  .n { width: 56px; text-align: right; } .head .n { justify-content: flex-end; } .k { width: 48px; } .e { width: 62px; } .g { width: 150px; }
  aside { display: flex; flex-direction: column; gap: 16px; padding: 22px; background: var(--surface); overflow: auto; } aside > :global(*) { flex-shrink: 0; } aside > :global(.cover) { max-width: min(100%, 38vh); }
  aside h2 { display: -webkit-box; -webkit-line-clamp: 3; line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; } .ar { font-size: var(--f-3); color: var(--muted); margin-top: 4px !important; }
  .ctl { display: flex; align-items: center; gap: 8px; } .pl { width: 48px !important; height: 48px !important; }
  dl { display: flex; gap: 32px; margin: 0; } dt { font-size: var(--f-1); color: var(--muted); } dd { margin: 0; font-size: var(--f-4); font-weight: 600; }
  .mx { display: grid; gap: 10px; } .mh { display: flex; justify-content: space-between; font-size: var(--f-3); } .mix { display: flex !important; gap: 12px; font-weight: 400; line-height: 1.3; min-width: 0; } .mix:hover { background: none !important; text-decoration: underline; }
  .none { padding: 80px; text-align: center; }
  @media (max-width: 1340px) { .g { width: 110px; } .row { gap: 12px; } }
</style>
