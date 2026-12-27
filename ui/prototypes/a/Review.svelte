<script lang="ts">
  // A: one question fills the page. A group of songs with the same answer is one question.
  import { Check, ChevronDown, Pause, Play, SkipForward, Undo2, X } from '@lucide/svelte'
  import { fly } from 'svelte/transition'
  import Change from '../kit/Change.svelte'
  import Cover from '../kit/Cover.svelte'
  import Facts from '../kit/Facts.svelte'
  import Wave from '../kit/Wave.svelte'
  import { answer, counts, follow, groups, isOpen, load, minutes, ms, name, opts, player, plural, review, skipBy, time, toggle, typing, undo, type Group, type Question } from '../kit/state.svelte'

  const all = groups()
  let started = $state(false)
  let only = $state<string | null>(null)
  let single = $state<string | null>(null) // group answered song by song
  let at = $state(0) // which song of the group is in front
  let list = $state(false)
  let preview = $state(false)
  let back = $state(false)

  const open = $derived(all.filter((g) => (!only || g.kind === only) && g.items.some(isOpen)))
  const g = $derived<Group | undefined>(open[0])
  const left = $derived(g ? g.items.filter(isOpen) : [])
  const one = $derived(!!g && (single === g.key || left.length === 1))
  const q = $derived<Question | undefined>(left[Math.min(at, left.length - 1)])
  const total = $derived(all.filter((x) => !only || x.kind === only).length)
  const c = $derived(counts())
  const n = $derived(c.genre + c.detail + c.recording)
  const KIND = { genre: ['Genres', 'Songs that sound like a genre you already have'], detail: ['Missing details', 'Label, year, album or title, found elsewhere'], recording: ['Which recording?', 'Songs where several releases fit'] } as const
  const last = $derived(review.history.at(-1))
  const done = $derived(Object.values(review.answers).filter((a) => a !== 'skip' && a !== 'no').length)

  function say(value: string) {
    if (!g || !q) return
    const qs = one ? [q] : left
    const what = g.kind === 'genre' ? g.title : g.title.split(' from ')[0]
    const text = value === 'skip' ? `Skipped ${plural(qs.length, 'song')}` : value === 'no' ? `Not ${what}: ${plural(qs.length, 'song')}` : g.kind === 'recording' ? `Recording chosen for ${g.title}` : `${what} added to ${plural(qs.length, 'song')}`
    back = false
    answer(qs, value, text)
    if (!one) at = 0
    preview = false
    follow(q)
  }
  function step(d: number) {
    if (left.length < 2) return
    at = (at + d + left.length) % left.length
    load(left[at].song, player.playing)
  }
  function takeBack() {
    back = true
    undo()
  }
  function key(e: KeyboardEvent) {
    if ((e.ctrlKey || e.metaKey) && e.key === 'z') return e.preventDefault(), takeBack()
    if (typing(e)) return
    const k = e.key.toLowerCase()
    if (!started) return void (k === 'enter' && n && !(e.target instanceof HTMLButtonElement) && (started = true))
    if (k === 'z' || k === 'u') takeBack()
    else if (!q) return
    else if (k === ' ') toggle(q.song)
    else if (k === 'arrowright') step(1)
    else if (k === 'arrowleft') step(-1)
    else if (k === 'escape') preview ? (preview = false) : (started = false)
    else if (g!.kind === 'recording' && '123'.includes(k) && q.cands![+k - 1]) say(k)
    else if ((k === 'y' || k === 'enter') && !(k === 'enter' && e.target instanceof HTMLButtonElement)) say(g!.kind === 'recording' ? '1' : 'yes')
    else if (k === 'n') say('no')
    else if (k === 's') say('skip')
    else if (k === 'o' && left.length > 1) single = one ? null : g!.key
    else return
    e.preventDefault()
  }
</script>

<svelte:window onkeydown={key} />

{#if !started}
  <div class="start">
    {#if !n}
      <h1>Nothing needs you</h1>
      <p class="lead">Every suggestion is answered. New ones turn up here after a scan or an online search.</p>
      <div class="go"><a class="button" href="#a/library">Back to the library</a></div>
    {:else}
      <h1>{plural(open.length, 'question')}, {minutes(open.length)}</h1>
      <p class="lead">One answer often settles many songs: together these settle {plural(n, 'suggestion')}. Your files stay as they are, and every answer can be undone.</p>
      <div class="go">
        <button class="primary big" onclick={() => ((only = null), (started = true))}><Play size={18} fill="currentColor" /> Start <kbd>Enter</kbd></button>
        <button class="big ghost" onclick={() => (list = !list)} aria-expanded={list}>{list ? 'Hide the list' : 'See them as a list'}</button>
      </div>
      {#if !list}
        <div class="kinds">
          {#each ['genre', 'detail', 'recording'] as const as k (k)}
            {@const gs = all.filter((x) => x.kind === k && x.items.some(isOpen))}
            {#if gs.length}
              <button class="kind" onclick={() => ((only = k), (started = true))}>
                <span class="fan">{#each [...new Map(gs.flatMap((x) => x.items).map((x) => [x.song.base, x.song])).values()].filter((s) => s.art).slice(0, 5) as s, i (s.id)}<span style:left="{i * 17}%"><Cover song={s} size="100%" /></span>{/each}</span>
                <b>{KIND[k][0]}</b><span class="sec">{KIND[k][1]}</span>
                <span class="sec num"><strong>{plural(gs.length, 'question')}</strong> for {plural(c[k], 'song')}</span>
              </button>
            {/if}
          {/each}
        </div>
      {:else}
        <ul class="list">
          {#each open as x (x.key)}
            <li><button class="round" aria-label="Listen to {x.items[0].song.title}" onclick={() => toggle(x.items[0].song)}>{#if player.playing && player.song?.id === x.items[0].song.id}<Pause size={16} fill="currentColor" />{:else}<Play size={16} fill="currentColor" />{/if}</button>
              <Cover song={x.items[0].song} size="var(--thumb)" /><span class="clip"><b>{x.ask}</b> <span class="sec">{x.kind === 'recording' ? name(x.items[0].song) : ''}</span></span><span class="grow"></span>
              {#if x.kind !== 'recording'}<button onclick={() => answer(x.items.filter(isOpen), 'yes', `${x.title}: ${plural(x.items.length, 'song')}`)}><Check size={16} /> Yes</button><button class="ghost" onclick={() => answer(x.items.filter(isOpen), 'no', `Not ${x.title}`)}><X size={16} /> No</button>{/if}
              <button class="ghost" onclick={() => ((all.splice(all.indexOf(x), 1), all.unshift(x)), (only = null), (started = true))}>Open</button></li>
          {/each}
        </ul>
      {/if}
    {/if}
  </div>
{:else if g && q}
  <div class="flow">
    <div class="top">
      <button class="ghost" onclick={() => (started = false)}>All questions</button>
      <div class="track" role="progressbar" aria-label="Answered" aria-valuemin={0} aria-valuemax={total} aria-valuenow={total - open.length}><i style:width="{(100 * (total - open.length + (g.items.length - left.length) / g.items.length)) / total}%"></i></div>
      <span class="sec num">{open.length} to go</span>
    </div>

    {#key `${g.key}${one ? q.id : ''}`}
      <div class="focus" in:fly={{ x: back ? -48 : 48, duration: ms(200) }}>
        <div class="art">
          {#if left.length > 2 && !one}<span class="pile p2"><Cover song={left[(at + 2) % left.length].song} radius={8} /></span><span class="pile p1"><Cover song={left[(at + 1) % left.length].song} radius={8} /></span>{/if}
          <button class="front" onclick={() => toggle(q.song)} aria-label={player.playing && player.song?.id === q.song.id ? 'Pause' : `Listen to ${q.song.title}`}>
            <Cover song={q.song} radius={8} /><span class="disc">{#if player.playing && player.song?.id === q.song.id}<Pause size={30} fill="currentColor" strokeWidth={0} />{:else}<Play size={30} fill="currentColor" strokeWidth={0} />{/if}</span><kbd class="sp">Space</kbd>
          </button>
        </div>
        <div class="body">
          <h1>{one && g.kind === 'genre' ? `Is this ${g.title}?` : g.ask}</h1>
          <p class="why">{one ? q.why : g.why}.</p>

          <div class="song">
            <div class="who"><strong class="t">{name(q.song)}</strong><span class="sec">{q.song.artist}</span></div>
            <Wave song={q.song} height={72} />
            <Facts song={q.song} genre={g.kind !== 'genre'} />
          </div>

          {#if g.kind === 'recording'}
            <div class="cands">
              {#each q.cands! as x, i (i)}
                {@const a = q.cands![0]}
                <button class="cand" onclick={() => say(String(i + 1))}>
                  <span class="ch"><kbd>{i + 1}</kbd>{#if i === 0}<span class="best">Best match</span>{/if}</span>
                  <b class={{ dif: x.mix !== a.mix }}>{x.mix ?? 'No mix name'}</b>
                  <span class={{ dif: Math.abs(x.dur - q.song.dur) > 3 }}>{time(x.dur)}{Math.abs(x.dur - q.song.dur) > 3 ? `, ${Math.round(x.dur - q.song.dur)} s longer than your file` : ', like your file'}</span>
                  <span class={{ dif: x.label !== a.label }}>{x.label}</span><span class={{ dif: x.year !== a.year }}>{x.year}</span>
                </button>
              {/each}
            </div>
          {:else}
            <Change {q} />
          {/if}

          <div class="acts">
            {#if g.kind !== 'recording'}<button class="primary big" onclick={() => say('yes')}><Check size={20} /> {one ? 'Yes' : `Yes, all ${left.length}`} <kbd>Y</kbd></button>{/if}
            <button class="big" onclick={() => say('no')}><X size={20} /> {g.kind === 'recording' ? 'None of these' : one ? 'No' : 'No, none'} <kbd>N</kbd></button>
            {#if left.length > 1 && !one}<button class="big" onclick={() => (single = g.key)}>One by one <kbd>O</kbd></button>{/if}
            <button class="big ghost" onclick={() => say('skip')}><SkipForward size={18} /> Later <kbd>S</kbd></button>
          </div>
        </div>
      </div>
    {/key}

    <div class="foot">
      {#if left.length > 1}
        <div class="strip">
          <span class="sec">{one ? `Song ${g.items.length - left.length + 1} of ${g.items.length} in ${g.title}` : 'Listen to a few'} <kbd>←</kbd> <kbd>→</kbd></span>
          {#each left.slice(0, 11) as x, i (x.id)}<button class={{ mini: true, on: i === at }} aria-label="Listen to {x.song.title}" title="{x.song.artist}: {name(x.song)}" onclick={() => ((at = i), load(x.song))}><Cover song={x.song} radius={4} /></button>{/each}
          {#if left.length > 11}<button class="ghost" aria-expanded={preview} onclick={() => (preview = !preview)}>and {left.length - 11} more <ChevronDown size={16} /></button>{/if}
        </div>
      {/if}
      {#if preview}<ul class="pre">{#each left.slice(0, 200) as x (x.id)}<li><span class="clip"><b>{name(x.song)}</b> <span class="sec">{x.song.artist}</span></span><Change q={x} small /></li>{/each}</ul>{/if}
    </div>
  </div>
{:else}
  <div class="start" in:fly={{ y: 16, duration: ms(240) }}>
    <h1>That’s all of them</h1>
    <p class="lead">{plural(done, 'song')} got better in {plural(review.history.length, 'answer')}. {Object.values(review.answers).filter((a) => a === 'skip').length ? 'What you left for later comes back next time.' : ''}</p>
    <div class="wall">{#each review.all.filter((x) => review.answers[x.id] && !['no', 'skip'].includes(review.answers[x.id])).slice(0, 40) as x, i (x.id)}<span in:fly|global={{ y: 14, duration: ms(220), delay: ms(i * 12) }}><Cover song={x.song} radius={5} /></span>{/each}</div>
    <div class="go"><a class="button primary" href="#a/library">Back to the library</a><button class="ghost big" onclick={takeBack}><Undo2 size={18} /> Undo the last one <kbd>Z</kbd></button></div>
  </div>
{/if}

{#if last && started && g}
  {#key review.history.length}<div class="toast float" role="status" in:fly={{ y: 12, duration: ms(160) }}>{last.text}<button class="ghost" onclick={takeBack}><Undo2 size={16} /> Undo <kbd>Z</kbd></button></div>{/key}
{/if}

<style>
  .start { height: 100%; overflow: auto; max-width: 1120px; margin: 0 auto; padding: min(9vh, 88px) 32px 48px; }
  .start h1 { font-size: var(--f-7); }
  .lead { font-size: var(--f-4); color: var(--muted); margin: 14px 0 0; max-width: 40em; }
  .go { display: flex; gap: 12px; margin: 32px 0 44px; }
  .go .button { min-height: var(--hit-l); padding: 0 22px; font-size: var(--f-3); }
  .kinds { display: grid; grid-template-columns: repeat(3, 1fr); gap: 40px; }
  .kind { display: grid; justify-content: stretch; justify-items: start; align-content: start; gap: 5px; background: none !important; padding: 0 !important; text-align: left; white-space: normal; font-size: var(--f-3); }
  .kind:hover { background: none !important; }
  .kind b { font-size: var(--f-4); }
  .fan { position: relative; display: block; width: 100%; aspect-ratio: 2.6; margin-bottom: 12px; }
  .fan > span { position: absolute; top: 0; width: 32%; transition: transform var(--slow) var(--ease); box-shadow: -8px 0 16px -6px rgb(0 0 0 / 0.55); }
  .kind:hover .fan > span:nth-child(n + 2) { transform: translateX(8%); }
  .list { list-style: none; margin: 0; padding: 0; }
  .list li { display: flex; align-items: center; gap: 12px; min-height: calc(var(--row) + 8px); border-bottom: 1px solid var(--border); }
  .flow { height: 100%; display: flex; flex-direction: column; max-width: 1240px; margin: 0 auto; padding: 8px 32px 20px; }
  .top { display: flex; align-items: center; gap: 18px; }
  .track { flex: 1; height: 4px; border-radius: 4px; background: var(--surface-3); }
  .track i { display: block; height: 100%; border-radius: 4px; background: var(--text); transition: width var(--slow) var(--ease); }
  .focus { flex: 1; min-height: 0; display: grid; grid-template-columns: minmax(240px, 0.72fr) 1fr; gap: 56px; align-items: center; }
  .art { position: relative; }
  .front { position: relative; display: block; width: 100%; padding: 0 !important; background: none; }
  .disc { position: absolute; inset: 0; margin: auto; width: 76px; height: 76px; display: grid; place-items: center; border-radius: 50%; background: rgb(0 0 0 / 0.62); color: #fff; }
  .sp { position: absolute; left: 50%; bottom: 14px; transform: translateX(-50%); background: rgb(0 0 0 / 0.62) !important; color: #fff !important; }
  .pile { position: absolute; inset: 0; }
  .p1 { transform: translate(14px, -12px) scale(0.985); filter: brightness(0.62); }
  .p2 { transform: translate(28px, -24px) scale(0.97); filter: brightness(0.38); }
  .body { display: grid; gap: 18px; min-width: 0; }
  .why { font-size: var(--f-3); color: var(--muted); margin-top: -12px !important; }
  .song { display: grid; gap: 10px; }
  .who { display: grid; min-width: 0; }
  .t { font-size: var(--f-4); overflow: hidden; display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2; -webkit-box-orient: vertical; }
  .who .sec { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-size: var(--f-3); }
  .acts { display: flex; gap: 8px; margin-top: 6px; }
  .cands { display: grid; grid-auto-flow: column; grid-auto-columns: 1fr; gap: 10px; }
  .cand { display: grid; justify-content: stretch; justify-items: start; align-content: start; gap: 4px; padding: 14px !important; white-space: normal; text-align: left; border-radius: 8px; color: var(--muted); font-weight: 400; }
  .cand b { color: var(--text); font-size: var(--f-3); }
  .ch { display: flex; gap: 8px; align-items: center; margin-bottom: 4px; }
  .best { color: var(--ok); font-weight: 600; font-size: var(--f-1); }
  .cand .dif { color: var(--warn); }
  .foot { min-height: 60px; position: relative; padding-right: 330px; }
  .strip { display: flex; align-items: center; gap: 6px; }
  .strip .sec { margin-right: 10px; white-space: nowrap; }
  .mini { width: 44px; height: 44px; min-height: 0 !important; padding: 2px !important; background: none; border-radius: 6px; }
  .mini.on { box-shadow: 0 0 0 2px var(--accent); }
  .pre { position: absolute; bottom: 58px; left: 0; right: 0; max-height: 46vh; overflow: auto; margin: 0; padding: 8px 16px; list-style: none; background: var(--surface-2); border: 1px solid var(--border-strong); border-radius: 8px; box-shadow: var(--shadow); }
  .pre li { display: flex; justify-content: space-between; gap: 24px; padding: 8px 0; }
  .wall { display: grid; grid-template-columns: repeat(10, 1fr); gap: 8px; margin-top: 32px; }
  .toast { position: fixed; right: 28px; bottom: 22px; display: flex; align-items: center; gap: 12px; padding: 8px 8px 8px 16px; font-size: var(--f-2); }
  @media (max-height: 800px) { .focus { grid-template-columns: minmax(220px, 0.56fr) 1fr; gap: 44px; } .body { gap: 14px; } }
</style>
