// The AI fact search (M16): its state, and money in plain words.

export type AiStatus = {
  enabled: boolean
  key: 'store' | 'env' | null
  model: string
  limit_usd: number
  spent_usd: number
  answers: { found: number; uncertain: number; not_found: number }
  fields: string[]
}

export type AiEstimate = AiStatus & { selected: number; questions: number; typical_usd: number; most_usd: number }

export const MAX_TRACKS = 500

export function dollars(usd: number): string {
  if (usd > 0 && usd < 0.01) return 'less than $0.01'
  return `$${usd.toFixed(2)}`
}
