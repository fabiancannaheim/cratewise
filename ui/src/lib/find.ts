const plain = (s: string) => s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase()

/** Is everything that was typed in there? In any order, with or without accents: "bjork hyper". */
export function finds(text: string, typed: string): boolean {
  const there = plain(text)
  return plain(typed).split(/\s+/).every((w) => there.includes(w))
}

export const songText = (s: { artist?: string | null; title?: string | null; mix?: string | null; album?: string | null }) =>
  `${s.artist ?? ''} ${s.title ?? ''} ${s.mix ?? ''} ${s.album ?? ''}`
