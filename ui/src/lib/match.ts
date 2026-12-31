// Shared wording and colours for playlist matching (one colour per status everywhere).
import type { MatchCounts, MatchStatus, MatchedFile } from './api'

export const STATUS: Record<MatchStatus, { label: string; short: string; color: string; fill: string; help: string }> = {
  owned: {
    label: 'In your library',
    short: 'Owned',
    color: 'var(--ok)',
    fill: 'var(--ok-fill)',
    help: 'The same recording is in your library.',
  },
  owned_edit: {
    label: 'Other edit owned',
    short: 'Other edit',
    color: 'color-mix(in oklab, var(--series-1) 60%, var(--text))',
    fill: 'var(--series-1)',
    help: 'You have the same song in another edit (e.g. Extended Mix instead of Radio Edit). Counts as owned.',
  },
  uncertain: {
    label: 'Please check',
    short: 'Check',
    color: 'var(--warn)',
    fill: 'var(--warn-fill)',
    help: 'Probably the same song, but artist or title differ a little. Confirm or reject it.',
  },
  missing: {
    label: 'Missing',
    short: 'Missing',
    color: 'var(--missing)',
    fill: 'var(--bad-fill)',
    help: "Not in your library. Remixes, dubs and other versions don't count (they're shown as hints).",
  },
}

export const ORDER: MatchStatus[] = ['owned', 'owned_edit', 'uncertain', 'missing']

export function ownedShare(c: MatchCounts): number {
  const total = ORDER.reduce((n, s) => n + c[s], 0)
  return total ? (c.owned + c.owned_edit) / total : 0
}

export function fileFormat(f: Pick<MatchedFile, 'ext' | 'is_lossless' | 'bitrate_kbps'>): string {
  const ext = (f.ext || '?').toUpperCase()
  if (f.is_lossless) return ext
  return f.bitrate_kbps ? `${ext} ${f.bitrate_kbps}` : ext
}
