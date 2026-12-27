// Live numbers for the sidebar: what's waiting for the user on each page.
// Refreshed when a job finishes and whenever the page changes.

import { api, type Playlist, type Stats } from "./api";

export const counts = $state<{
  tracks: number | null;
  duplicates: number;
  issues: number;
  toCheck: number;
  review: number;
}>({
  tracks: null,
  duplicates: 0,
  issues: 0,
  toCheck: 0,
  review: 0,
});

let pending: Promise<void> | null = null;
let first = true;

export function refreshCounts(): Promise<void> {
  pending ??= (async () => {
    // The first count after a start matches every playlist (seconds): the page goes first.
    if (first) await new Promise((r) => setTimeout(r, 1500));
    first = false;
    try {
      const [s, pl, rv] = await Promise.all([
        api.get<Stats>("/api/stats"),
        api.get<Playlist[]>("/api/playlists").catch(() => [] as Playlist[]),
        api
          .get<{ questions: number }>("/api/review/count")
          .catch(() => ({ questions: 0 })),
      ]);
      counts.tracks = s.totals.tracks;
      counts.duplicates = s.problems.duplicate_groups;
      counts.issues = s.problems.open_issues;
      counts.toCheck = pl.reduce((n, p) => n + (p.counts?.uncertain ?? 0), 0);
      counts.review = rv.questions;
    } catch {
      /* keep the last numbers */
    } finally {
      pending = null;
    }
  })();
  return pending;
}
