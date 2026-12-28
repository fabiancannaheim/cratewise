// Hash-based routing: `#/library?bpm_min=122&key=8A`. Filters live in the URL, so a
// view can be bookmarked and the browser's back button works.

function parse(): { page: string; params: URLSearchParams } {
  const hash = location.hash.replace(/^#\/?/, '')
  const [page, query = ''] = hash.split('?', 2)
  return { page: page || 'library', params: new URLSearchParams(query) }
}

export const route = $state(parse())

window.addEventListener('hashchange', () => {
  const next = parse()
  route.page = next.page
  route.params = next.params
})

export function href(page: string, params: Record<string, string | number | boolean> = {}): string {
  const qs = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) qs.set(k, String(v))
  const s = qs.toString()
  return `#/${page}${s ? `?${s}` : ''}`
}

export function navigate(page: string, params: URLSearchParams | Record<string, string> = {}): void {
  const qs = params instanceof URLSearchParams ? params : new URLSearchParams(params)
  const s = qs.toString()
  location.hash = `#/${page}${s ? `?${s}` : ''}`
}

/** Change the current page's query without adding a history entry for every keystroke. */
export function replaceParams(params: URLSearchParams): void {
  if (parse().page !== route.page) return // already on the way to another page
  const s = params.toString()
  const url = `#/${route.page}${s ? `?${s}` : ''}`
  if (url === location.hash) return
  history.replaceState(null, '', url)
  route.params = new URLSearchParams(s)
}
