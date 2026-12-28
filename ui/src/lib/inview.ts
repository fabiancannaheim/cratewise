import { prefersReducedMotion } from 'svelte/motion'

/** For charts that build themselves up the first time they are seen: `data-seen` is "no" until
 * then, "yes" afterwards (styles: "Entrances" in app.css). Without motion they are there at once. */
export function inview(node: HTMLElement): () => void {
  if (prefersReducedMotion.current) return () => {}
  node.dataset.seen = 'no'
  const eye = new IntersectionObserver(
    (all) => {
      if (!all.some((e) => e.isIntersecting)) return
      node.dataset.seen = 'yes'
      eye.disconnect()
    },
    { rootMargin: '0px 0px -8% 0px' },
  )
  eye.observe(node)
  return () => eye.disconnect()
}
