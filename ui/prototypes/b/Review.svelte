<script lang="ts">
  // B: the whole group as covers on a table. Take out what doesn't belong, then answer once.
  import { Check, Play, Undo2, X, SkipForward } from '@lucide/svelte'
  import { fly } from 'svelte/transition'
  import Change from '../kit/Change.svelte'
  import Cover from '../kit/Cover.svelte'
  import Facts from '../kit/Facts.svelte'
  import Wave from '../kit/Wave.svelte'
  import { answer, counts, follow, groups, isOpen, load, minutes, ms, name, opts, player, plural, review, time, toggle, typing, undo, type Group, type Question } from '../kit/state.svelte'
  const base = groups()
  // All recording questions share one table.
  const recs = base.filter((g) => g.kind === 'recording').flatMap((g) => g.items)
  const all: Group[] = [...base.filter((g) => g.kind !== 'recording'), ...(recs.length ? [{ key: 'rec', kind: 'recording' as const, title: 'Which recording', ask: 'The best match is chosen. Change any that’s wrong.', yes: '', why: '', items: recs }] : [])]
  let key0 = $state<string | null>(null)
  let out = $state<Set<number>>(new Set())
  let choice = $state<Record<number, number>>({})
  let at = $state(0)
  let top = $state(0), wide = $state(1000), tall = $state(500)
  let box = $state<HTMLElement>()
  const open = $derived(all.filter((g) => g.items.some(isOpen)))
  const g = $derived(open.find((x) => x.key === key0) ?? open[0])
  const left = $derived(g ? g.items.filter(isOpen) : [])
  const q = $derived<Question | undefined>(left[Math.min(at, left.length - 1)])
  const keep = $derived(left.filter((x) => !out.has(x.id)))
  const n = $derived(Object.values(counts()).reduce((a, b) => a + b, 0))
  const last = $derived(review.history.at(-1))
  const MIN = $derived(g?.kind === 'recording' ? { comfortable: 330, cozy: 290, compact: 250 }[opts.density]! : { comfortable: 148, cozy: 122, compact: 96 }[opts.density]!)
  const per = $derived(Math.max(1, Math.floor((wide + 16) / (MIN + 16))))
  const SIZE = $derived(Math.floor((wide + 16) / per) - 16)
  const H = $derived(g?.kind === 'recording' ? { comfortable: 236, cozy: 214, compact: 188 }[opts.density]! : SIZE + { comfortable: 68, cozy: 60, compact: 52 }[opts.density]!)
  const first = $derived(Math.max(0, Math.floor(top / H) - 1) * per)
  const seen = $derived(left.slice(first, first + (Math.ceil(tall / H) + 3) * per).map((x, k) => ({ x, i: first + k })))
  function pick(k: string) { key0 = k; at = 0; out = new Set(); if (box) box.scrollTop = 0 }
  function say(v: 'yes' | 'skip') {
    if (!g) return
    if (v === 'skip') return pick(open[(open.indexOf(g) + 1) % open.length].key)
    const yes = keep, no = left.filter((x) => out.has(x.id))
    const text = g.kind === 'recording' ? `${plural(yes.length, 'recording')} chosen` : `${g.kind === 'genre' ? g.title : g.title.split(' from ')[0]} for ${plural(yes.length, 'song')}${no.length ? `, not for ${no.length}` : ''}`
    const next = open[open.indexOf(g) + 1]?.key ?? open[0].key
    answer([...yes, ...no], 'yes', text)
    for (const x of no) review.answers[x.id] = 'no'
    pick(next)
  }
  function flip(x: Question) { const s = new Set(out); s.has(x.id) ? s.delete(x.id) : s.add(x.id); out = s }
  function go(i: number) {
    at = Math.max(0, Math.min(left.length - 1, i))
    const y = Math.floor(at / per) * H
    if (box) { if (y < box.scrollTop) box.scrollTop = y; else if (y + H > box.scrollTop + tall) box.scrollTop = y + H - tall }
    follow(left[at]?.song)
  }
  function takeBack() { const ids = undo(); const b = all.find((x) => x.items.some((i) => ids.includes(i.id))); if (b) pick(b.key) }
  function keys(e: KeyboardEvent) {
    if ((e.ctrlKey || e.metaKey) && e.key === 'z') return e.preventDefault(), takeBack()
    if (typing(e)) return
    const k = e.key.toLowerCase()
    if (k === 'z') takeBack()
    else if (!q || !g) return
    else if (k === 'arrowright') go(at + 1)
    else if (k === 'arrowleft') go(at - 1)
    else if (k === 'arrowdown') go(at + per)
    else if (k === 'arrowup') go(at - per)
    else if (k === ' ') toggle(q.song)
    else if (k === 'x') flip(q)
    else if (g.kind === 'recording' && '123'.includes(k) && q.cands![+k - 1]) choice[q.id] = +k - 1
    else if (k === 'enter') say('yes')
    else if (k === 's') say('skip')
    else if (k === 'n') out = out.size === left.length ? new Set() : new Set(left.map((x) => x.id))
    else return
    e.preventDefault()
  }
</script>

<svelte:window onkeydown={keys} />
{#if !g || !q}
  <div class="end" in:fly={{ y: 16, duration: ms(240) }}><h1>{review.all.length ? 'Every crate is sorted' : 'No crates to sort'}</h1><p class="lead">{review.all.length ? `${plural(Object.values(review.answers).filter((a) => a === 'yes').length, 'song')} got better in ${plural(review.history.length, 'answer')}.` : 'New suggestions turn up here after a scan or an online search.'}</p><div class="go">{#if review.history.length}<button class="big" onclick={takeBack}><Undo2 size={18} /> Undo the last one <kbd>Z</kbd></button>{/if}<a class="button primary" href="#b/library">Back to the library</a></div></div>
{:else}
  <div class="pg">
    <div class="crates" role="tablist" aria-label="Crates">
      {#each open as x (x.key)}<button role="tab" aria-selected={x.key === g.key} class={{ tab: true, on: x.key === g.key }} onclick={() => pick(x.key)}><Cover song={x.items[0].song} size="44px" radius={4} /><span><b>{x.title}</b><span class="cap num">{x.items.filter(isOpen).length} songs</span></span></button>{/each}
    </div>
    <header>
      <div class="grow"><h1>{g.kind === 'genre' ? `Everything here is ${g.title}?` : g.ask}</h1><p class="lead">{g.kind === 'recording' ? 'Several releases sound the same.' : 'Take out what doesn’t belong, then answer for the rest.'} {plural(open.length, 'crate')} left, {minutes(open.length * 2)}.</p></div>
      <button class="big ghost" onclick={() => say('skip')}><SkipForward size={18} /> Later <kbd>S</kbd></button>
      <button class="big primary" onclick={() => say('yes')}><Check size={20} /> {keep.length ? (g.kind === 'recording' ? `Use these ${keep.length}` : `Yes to ${keep.length}`) : 'No to all'}{out.size && keep.length ? `, no to ${out.size}` : ''} <kbd>Enter</kbd></button>
    </header>
    <div class="wall" bind:this={box} bind:clientWidth={wide} bind:clientHeight={tall} onscroll={() => (top = box!.scrollTop)}>
      <div style:height="{Math.ceil(left.length / per) * H}px"></div>
      {#key g.key}{#each seen as { x, i } (x.id)}
        <div class={{ rec: true, out: out.has(x.id), at: i === at, play: player.playing && player.song?.id === x.song.id }} style:left="{(i % per) * (SIZE + 16)}px" style:top="{Math.floor(i / per) * H}px" style:width="{SIZE}px" in:fly={{ y: 10, duration: ms(180), delay: ms(Math.min(i, 24) * 8) }}>
          {#if g.kind === 'recording'}
            <div class="rh"><button class="im s" aria-label="Listen to {x.song.title}" onclick={() => ((at = i), toggle(x.song))}><Cover song={x.song} size="64px" radius={5} /></button><span class="clip"><b>{x.song.title}</b><br /><span class="sec">{x.song.artist}, {time(x.song.dur)}</span></span></div>
            {#each x.cands! as cnd, k (k)}<button class={{ opt: true, sel: (choice[x.id] ?? 0) === k }} onclick={() => ((at = i), (choice[x.id] = k))}><kbd>{k + 1}</kbd><span class="clip">{cnd.mix ?? 'No mix name'}, {cnd.label} {cnd.year}</span><span class="num">{time(cnd.dur)}</span></button>{/each}
          {:else}
            <button class="im" aria-label="Listen to {x.song.title}" onclick={() => ((at = i), toggle(x.song))}><Cover song={x.song} radius={6} /><span class="pl"><Play size={26} fill="currentColor" strokeWidth={0} /></span></button>
            <button class="x round" aria-pressed={out.has(x.id)} aria-label={out.has(x.id) ? 'Put back' : 'Take out'} title={out.has(x.id) ? 'Put back' : 'Take out'} onclick={() => ((at = i), flip(x))}><X size={18} /></button>
            <strong class="clip">{x.song.title}</strong><span class="cap clip">{x.fields ? x.fields.map((f) => f.next).join(', ') : x.song.artist}</span>
          {/if}
        </div>
      {/each}{/key}
    </div>
    <div class="deck">
      <Cover song={q.song} size="76px" /><div class="who"><b class="clip">{name(q.song)}</b><span class="sec clip">{q.song.artist}</span><span class="cap clip">{q.why}</span></div>
      <div class="w"><Wave song={q.song} height={56} /></div>
      <div class="ch">{#if g.kind === 'recording'}<Facts song={q.song} />{:else}<Change {q} small />{/if}</div>
      <button onclick={() => toggle(q.song)}>{player.playing ? 'Pause' : 'Play'} <kbd>Space</kbd></button>{#if g.kind !== 'recording'}<button onclick={() => flip(q)}>{out.has(q.id) ? 'Put back' : 'Take out'} <kbd>X</kbd></button>{/if}
    </div>
  </div>
{/if}
{#if last && q}{#key review.history.length}<div class="toast float" role="status" in:fly={{ y: 12, duration: ms(160) }}>{last.text}<button class="ghost" onclick={takeBack}><Undo2 size={16} /> Undo <kbd>Z</kbd></button></div>{/key}{/if}

<style>
  .pg { height: 100%; display: flex; flex-direction: column; }
  .crates { display: flex; gap: 6px; overflow-x: auto; padding: 14px 28px 10px; }
  :global(.app) .tab, .tab { display: flex; gap: 10px; padding: 6px 14px 6px 6px !important; background: none; text-align: left; border-radius: 8px; font-weight: 400; flex: none; }
  .tab span { display: grid; } .tab b { font-weight: 600; font-size: var(--f-2); } .tab.on { background: var(--surface-3); box-shadow: inset 0 -3px 0 var(--accent); }
  header { display: flex; align-items: center; gap: 12px; padding: 14px 32px 20px; }
  .lead { font-size: var(--f-3); color: var(--muted); margin-top: 6px !important; }
  .wall { flex: 1; min-height: 0; position: relative; overflow: hidden auto; margin: 0 32px; }
  .rec { position: absolute; display: grid; }
  :global(.app) .im, .im { position: relative; display: block; padding: 0; background: none; border-radius: 6px; margin: 3px 3px 7px; min-height: 0; }
  .at .im { box-shadow: 0 0 0 3px var(--accent); }
  .pl { position: absolute; inset: 0; display: grid; place-items: center; color: #fff; background: rgb(0 0 0 / 0.45); border-radius: 6px; opacity: 0; } .rec:hover .pl, .rec.play .pl { opacity: 1; }
  :global(.app) .x, .x { position: absolute; right: 9px; top: 9px; background: rgb(0 0 0 / 0.72); color: #fff; opacity: 0; } .rec:hover .x, .at .x, .out .x, .x:focus-visible { opacity: 1; }
  .out .im, .out strong { opacity: 0.28; } .out .x { background: var(--bad-fill); color: var(--on-status); } .out strong { text-decoration: line-through; }
  .rec strong { font-size: var(--f-2); padding: 0 3px; } .rec .cap { padding: 0 3px; }
  .rh { display: flex; gap: 12px; align-items: center; min-width: 0; margin-bottom: 4px; } .s { flex: none; }
  :global(.app) .opt, .opt { justify-content: flex-start; gap: 10px; font-weight: 400; margin-bottom: 4px; min-width: 0; background: none; color: var(--muted); } .opt .clip { flex: 1; text-align: left; } .opt.sel { background: var(--accent-row); color: var(--text); }
  .deck { display: flex; align-items: center; gap: 18px; padding: 12px 32px; background: var(--surface); }
  .who { display: grid; width: 230px; } .w { flex: 1; min-width: 120px; } .ch { width: 330px; }
  .toast { position: fixed; right: 32px; bottom: 114px; display: flex; align-items: center; gap: 12px; padding: 8px 8px 8px 16px; font-size: var(--f-2); }
  .end { padding: 14vh 64px; } .end h1 { font-size: var(--f-7); } .go { display: flex; gap: 12px; margin-top: 32px; } .go .button { min-height: var(--hit-l); padding: 0 22px; font-size: var(--f-3); }
</style>
