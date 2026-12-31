// Questions to the user in our own dialog: `if (await ask({...})) …`, or a name with `input`.

export type Question = {
  title: string
  text?: string
  /** What the button does, as a verb: "Remove key". */
  action: string
  danger?: boolean
  /** Ask for a line of text (the answer is that text). */
  /** Something to tick beside it. Ticked, the answer is 'option' instead of 'yes'. */
  option?: { label: string; on: boolean }
  input?: { label: string; placeholder?: string; value?: string }
}

export const asking = $state<{ q: Question | null }>({ q: null })
let answer: ((v: string | null) => void) | null = null

export function ask(q: Question): Promise<string | null> {
  answer?.(null)
  asking.q = q
  return new Promise((resolve) => (answer = resolve))
}

export function reply(v: string | null): void {
  asking.q = null
  answer?.(v)
  answer = null
}
