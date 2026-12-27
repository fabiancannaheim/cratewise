<script lang="ts">
  import AReview from './a/Review.svelte'
  import ALibrary from './a/Library.svelte'
  import BReview from './b/Review.svelte'
  import BLibrary from './b/Library.svelte'
  import CReview from './c/Review.svelte'
  import CLibrary from './c/Library.svelte'
  import Frame from './kit/Frame.svelte'
  import { opts, reset, player, toggle } from './kit/state.svelte'
  const PAGES = { a: { review: AReview, library: ALibrary }, b: { review: BReview, library: BLibrary }, c: { review: CReview, library: CLibrary } }
  const NAMES = { a: 'A · One at a time', b: 'B · The crate', c: 'C · The desk' }
  let run = $state(0)
  function read() {
    const [path, q] = location.hash.slice(1).split('?')
    const [p, page] = path.split('/')
    const x = new URLSearchParams(q)
    const amount = opts.amount
    Object.assign(opts, { proto: p in PAGES ? p : 'a', page: page === 'library' ? 'library' : 'review', density: x.get('d') ?? opts.density, theme: x.get('t') ?? opts.theme, amount: x.get('n') ?? opts.amount })
    if (amount !== opts.amount || !run) again()
  }
  function again() {
    reset()
    run++
  }
  read()
  $effect(() => {
    document.documentElement.dataset.theme = opts.theme
    document.documentElement.dataset.density = opts.density
  })
  const Page = $derived(PAGES[opts.proto as 'a'][opts.page as 'review'])
</script>

<svelte:window onhashchange={read} />
<div class="proto">
  <span>Prototype</span>
  {#each ['a', 'b', 'c'] as const as p (p)}<a class={{ on: opts.proto === p }} href="#{p}/{opts.page}">{NAMES[p]}</a>{/each}
  <i></i>
  {#each ['comfortable', 'cozy', 'compact'] as d (d)}<button class={{ on: opts.density === d }} onclick={() => (opts.density = d)}>{d}</button>{/each}
  <i></i>
  {#each ['dark', 'light'] as t (t)}<button class={{ on: opts.theme === t }} onclick={() => (opts.theme = t)}>{t}</button>{/each}
  <i></i>
  {#each [['none', 'nothing'], ['normal', 'hundreds'], ['many', 'thousands']] as [n, label] (n)}<button class={{ on: opts.amount === n }} onclick={() => ((opts.amount = n), again())}>{label}</button>{/each}
</div>
<div class="app">
  <Frame>{#key `${opts.proto}${opts.page}${run}`}<Page />{/key}</Frame>
</div>

<style>
  .proto { height: 34px; display: flex; align-items: center; gap: 4px; padding: 0 12px; font-size: 13px; background: #000; color: #aaa; }
  .proto a, .proto button { all: unset; cursor: pointer; padding: 4px 9px; border-radius: 4px; color: #aaa; }
  .proto a:focus-visible, .proto button:focus-visible { outline: 2px solid #45d6c4; }
  .proto .on { background: #333; color: #fff; }
  .proto i { width: 18px; }
</style>
