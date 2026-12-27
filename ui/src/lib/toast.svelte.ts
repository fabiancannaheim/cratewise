// Small notifications in the corner instead of text lines that push the page around.
// toast('12 files moved to quarantine', { action: { label: 'Undo', run: undo } })

export type ToastTone = 'ok' | 'error' | 'info'

export type Toast = {
  id: number
  text: string
  tone: ToastTone
  action?: { label: string; run: () => void; /** shown on the button */ key?: string }
}

export const toasts = $state<Toast[]>([])

let next = 1
const timers = new Map<number, ReturnType<typeof setTimeout>>()

export function dismiss(id: number): void {
  const i = toasts.findIndex((t) => t.id === id)
  if (i >= 0) toasts.splice(i, 1)
  clearTimeout(timers.get(id))
  timers.delete(id)
}

export function toast(
  text: string,
  opts: { tone?: ToastTone; action?: Toast['action']; timeout?: number } = {},
): number {
  const tone = opts.tone ?? 'ok'
  const id = next++
  toasts.push({ id, text, tone, action: opts.action })
  while (toasts.length > 4) dismiss(toasts[0].id)
  // Errors stay longer: they usually need reading.
  const ms = opts.timeout ?? (tone === 'error' ? 10000 : opts.action ? 8000 : 4500)
  if (ms > 0) timers.set(id, setTimeout(() => dismiss(id), ms))
  return id
}

/** Hold a toast open while the mouse is over it. */
export function hold(id: number): void {
  clearTimeout(timers.get(id))
  timers.delete(id)
}

export function release(id: number): void {
  if (!timers.has(id) && toasts.some((t) => t.id === id)) timers.set(id, setTimeout(() => dismiss(id), 3000))
}
