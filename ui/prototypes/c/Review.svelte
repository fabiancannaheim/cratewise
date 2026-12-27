<script lang="ts">
  // C: like a mailbox. All questions on the left, the one you are on at the right.
  import { Check, Circle, CircleCheck, CircleX, Pause, Play, Undo2, X } from '@lucide/svelte'
  import { fly } from 'svelte/transition'
  import Cover from '../kit/Cover.svelte'
  import Facts from '../kit/Facts.svelte'
  import Wave from '../kit/Wave.svelte'
  import { answer, follow, groups, isOpen, minutes, ms, name, opts, player, plural, review, time, toggle, typing, undo, type Question } from '../kit/state.svelte'
  const all = groups()
  type Line = { head: string; n: number } | { q: Question; g: (typeof all)[number] }
  const lines: Line[] = all.flatMap((g, i): Line[] => [...(g.kind !== 'recording' ? [{ head: g.title, n: g.items.length }] : all[i - 1]?.kind !== 'recording' ? [{ head: 'Which recording?', n: all.filter((x) => x.kind === 'recording').length }] : []), ...g.items.map((q) => ({ q, g }))])
  const flat = all.flatMap((g) => g.items.map((q) => ({ q, g })))
  let cur = $state(0), like = $state(false), top = $state(0), height = $state(600)
  let box = $state<HTMLElement>()
  const it = $derived(flat[cur])
  const now = $derived(it?.q.id)
  const same = $derived(it ? it.g.items.filter(isOpen) : [])
  const done = $derived(Object.keys(review.answers).length)
  const last = $derived(review.history.at(-1))
  const ROW = $derived({ comfortable: 60, cozy: 50, compact: 38 }[opts.density]!)
  const first = $derived(Math.max(0, Math.floor(top / ROW) - 6))
  const seen = $derived(lines.slice(first, first + Math.ceil(height / ROW) + 12).map((l, k) => ({ l, i: first + k })))
  function to(i: number) {
    cur = Math.max(0, Math.min(flat.length - 1, i))
    like = false
    const y = lines.findIndex((l) => 'q' in l && l.q.id === flat[cur].q.id) * ROW
    if (box && (y < box.scrollTop + ROW || y > box.scrollTop + height - 2 * ROW)) box.scrollTop = y - height / 3
    follow(flat[cur].q.song)
  }
  function say(v: string) {
    if (!it) return
    const qs = like ? same : [it.q]
    answer(qs, v, `${v === 'no' ? 'No' : 'Yes'} to ${plural(qs.length, 'song')}`)
    const n = flat.findIndex((x, i) => i > cur && isOpen(x.q))
    const m = n >= 0 ? n : flat.findIndex((x) => isOpen(x.q))
    if (m >= 0) to(m)
  }
  function takeBack() { const ids = undo(); if (ids.length) to(flat.findIndex((x) => x.q.id === ids[0])) }
  function keys(e: KeyboardEvent) {
    if ((e.ctrlKey || e.metaKey) && e.key === 'z') return e.preventDefault(), takeBack()
    if (typing(e) && !(e.target as HTMLInputElement).type?.includes('check')) return
    const k = e.key.toLowerCase()
    if (!it) return
    if (k === 'arrowdown' || k === 'j') to(cur + 1)
    else if (k === 'arrowup' || k === 'k') to(cur - 1)
    else if (k === ' ') toggle(it.q.song)
    else if (k === 'z') takeBack()
    else if (k === 'a') like = !like
    else if (k === 'n') say('no')
    else if (it.g.kind === 'recording' && '123'.includes(k) && it.q.cands![+k - 1]) say(k)
    else if (k === 'y' || (k === 'enter' && !(e.target instanceof HTMLButtonElement))) say(it.g.kind === 'recording' ? '1' : 'yes')
    else return
    e.preventDefault()
  }
</script>

<svelte:window onkeydown={keys} />
{#if !it}
  <div class="none"><h1>Nothing to review</h1><p class="sec">New suggestions turn up here after a scan or an online search.</p><a class="button primary" href="#c/library">Back to the library</a></div>
{:else}
<div class="desk">
  <section class="queue" aria-label="Questions">
    <div class="qh"><h2>Review</h2><p class="sec num">{done === flat.length ? 'All answered' : `${(flat.length - done).toLocaleString('en')} of ${flat.length.toLocaleString('en')} to go`}</p><div class="track"><i style:width="{(100 * done) / flat.length}%"></i></div></div>
    <div class="rows" bind:this={box} bind:clientHeight={height} onscroll={() => (top = box!.scrollTop)}>
      <div style:height="{lines.length * ROW}px"></div>
      {#each seen as { l, i } (i)}
        {#if 'head' in l}<div class="hd" style:top="{i * ROW}px" style:height="{ROW}px"><b class="clip">{l.head}</b><span class="sec num">{l.n}</span></div>
        {:else}{@const a = review.answers[l.q.id]}<button class={{ ln: true, on: l.q.id === now, dn: a !== undefined }} style:top="{i * ROW}px" style:height="{ROW}px" onclick={() => to(flat.findIndex((x) => x.q.id === l.q.id))}><Cover song={l.q.song} size="{ROW - 16}px" radius={4} /><span class="nm"><span class="clip">{l.q.song.title}</span>{#if opts.density !== 'compact'}<span class="cap clip">{l.q.song.artist}</span>{/if}</span>{#if a === undefined}<Circle size={16} color="var(--border-strong)" />{:else if a === 'no'}<CircleX size={16} color="var(--muted)" />{:else}<CircleCheck size={16} color="var(--ok)" />{/if}</button>{/if}
      {/each}
    </div>
  </section>
  {#key it.q.id}<section class="stage" in:fly={{ y: 10, duration: ms(150) }}>
    <div class="song"><button class="cov" aria-label="Listen" onclick={() => toggle(it.q.song)}><Cover song={it.q.song} radius={8} /></button>
      <div class="info"><h1>{name(it.q.song)}</h1><p class="ar">{it.q.song.artist}</p><Facts song={it.q.song} genre={it.g.kind !== 'genre'} /><Wave song={it.q.song} height={80} /><button class="pl" onclick={() => toggle(it.q.song)}>{#if player.playing}<Pause size={18} fill="currentColor" strokeWidth={0} /> Pause{:else}<Play size={18} fill="currentColor" strokeWidth={0} /> Listen{/if} <kbd>Space</kbd></button></div></div>
    <div class="q"><h2>{it.g.kind === 'genre' ? `Is this ${it.g.title}?` : it.g.kind === 'recording' ? 'Which recording is this?' : 'Use what was found?'}</h2><p class="sec">{it.q.why}.</p>
      <table><thead><tr><th></th><th>{it.g.kind === 'recording' ? 'Your file' : 'Now'}</th>{#if it.q.cands}{#each it.q.cands as _, i (i)}<th><kbd>{i + 1}</kbd> Recording {i + 1}</th>{/each}{:else}<th>Suggested</th>{/if}</tr></thead><tbody>
        {#if it.q.cands}
          {#each [['Mix', it.q.song.mix, (x: any) => x.mix], ['Length', time(it.q.song.dur), (x: any) => time(x.dur)], ['Label', it.q.song.label, (x: any) => x.label], ['Year', it.q.song.year, (x: any) => x.year]] as [l, now, f] (l)}<tr><th>{l}</th><td>{now ?? 'empty'}</td>{#each it.q.cands as x, i (i)}<td class={{ dif: (f as any)(x) !== now }}>{(f as any)(x) ?? 'No name'}</td>{/each}</tr>{/each}
          <tr><th></th><td></td>{#each it.q.cands as _, i (i)}<td><button class={{ primary: i === 0 }} onclick={() => say(String(i + 1))}>This one <kbd>{i + 1}</kbd></button></td>{/each}</tr>
        {:else if it.q.fields}{#each it.q.fields as f (f.label)}<tr><th>{f.label}</th><td>{f.now || 'empty'}</td><td class="new">{f.next}</td></tr>{/each}
        {:else}<tr><th>Genre</th><td>{it.q.now}</td><td class="new">{it.q.genre}</td></tr>{/if}
      </tbody></table></div>
    <div class="acts">{#if it.g.kind !== 'recording'}<button class="primary big" onclick={() => say('yes')}><Check size={20} /> Yes{like ? ` to ${same.length}` : ''} <kbd>Y</kbd></button>{/if}<button class="big" onclick={() => say('no')}><X size={20} /> {it.g.kind === 'recording' ? 'None of these' : `No${like ? ` to ${same.length}` : ''}`} <kbd>N</kbd></button>
      {#if same.length > 1 && it.g.kind !== 'recording'}<label class="like"><input type="checkbox" bind:checked={like} /> Same answer for all {same.length} like this <kbd>A</kbd></label>{/if}<span class="grow"></span>{#if last}<button class="ghost" onclick={takeBack}><Undo2 size={16} /> Undo: {last.text} <kbd>Z</kbd></button>{/if}</div>
  </section>{/key}
</div>{/if}

<style>
  .desk { height: 100%; display: grid; grid-template-columns: 330px minmax(0, 1fr); }
  .queue { display: flex; flex-direction: column; min-height: 0; border-right: 1px solid var(--border); } .qh { padding: 20px 20px 14px; display: grid; gap: 6px; }
  .track { height: 4px; border-radius: 4px; background: var(--surface-3); } .track i { display: block; height: 100%; border-radius: 4px; background: var(--ok-fill); transition: width var(--slow) var(--ease); }
  .rows { flex: 1; min-height: 0; position: relative; overflow: hidden auto; }
  .hd { position: absolute; left: 20px; right: 20px; display: flex; align-items: end; justify-content: space-between; gap: 10px; padding-bottom: 8px; }
  :global(.app) .ln, .ln { position: absolute; left: 8px; right: 8px; display: flex; gap: 12px; justify-content: flex-start; padding: 0 12px; background: none; font-weight: 400; } .nm { flex: 1; min-width: 0; display: grid; text-align: left; line-height: 1.3; font-size: var(--f-3); }
  :global(.app) .ln:hover { background: var(--surface-2); } :global(.app) .ln.on { background: var(--accent-row); } .ln.dn .nm { color: var(--muted); }
  .stage { overflow: auto; padding: 32px 44px; display: flex; flex-direction: column; gap: 30px; max-width: 1240px; }
  .song { display: grid; grid-template-columns: clamp(200px, 32vh, 320px) 1fr; gap: 32px; } .cov { padding: 0 !important; background: none; height: fit-content; } .info { min-width: 0; display: grid; gap: 10px; align-content: space-between; justify-items: start; } .info h1 { display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; } .info > :global(.wave), .info > :global(.times) { justify-self: stretch; } .ar { font-size: var(--f-4); color: var(--muted); }
  .q { display: grid; gap: 6px; } table { border-collapse: collapse; margin-top: 10px; font-size: var(--f-3); } th { text-align: left; font-weight: 400; color: var(--muted); font-size: var(--f-2); } th, td { padding: 9px 20px 9px 0; } tbody tr { border-top: 1px solid var(--border); } td { min-width: 120px; color: var(--muted); } .new { color: var(--text); font-weight: 600; font-size: var(--f-4); } .dif { color: var(--warn); font-weight: 600; }
  .acts { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; } .like { display: flex; gap: 10px; align-items: center; margin-left: 12px; cursor: pointer; }
  .none { padding: 14vh 64px; display: grid; gap: 18px; justify-items: start; }
</style>
