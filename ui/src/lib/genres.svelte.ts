// The own genre tree on the client (M15, D-037): loaded once, refreshed after edits.

import { api, errorText } from "./api";
import { toast } from "./toast.svelte";

export type GenreNode = {
  id: number;
  name: string;
  description: string | null;
  parents: number[];
  redundant_parents: number[];
  children: number[];
  aliases: string[];
  bpm_hint: [number, number] | null;
  tracks: number; // in or below
  direct: number; // exactly this genre
  created_by: "seed" | "user";
};

export type GenreTree = { nodes: GenreNode[]; total: number; no_genre: number };

export type TrackGenreInfo = {
  genres: {
    id: number;
    name: string;
    path: string[];
    sources: {
      source: string;
      raw_name: string | null;
      confidence: number;
      status: string;
    }[];
  }[];
  suggestions: {
    id: number;
    name: string;
    source: string;
    confidence: number;
  }[];
  rejected: { id: number; name: string }[];
  tag: string | null;
};

export type Unmapped = {
  raw: string;
  norm: string;
  source: string;
  tracks: number;
  examples: { id: number; artist: string | null; title: string | null }[];
  suggestions: { kind: "split" | "similar"; ids: number[]; names: string[] }[];
};

export type GenreDetail = {
  id: number;
  name: string;
  description: string | null;
  paths: string[][];
  aliases: string[];
  sources: Record<string, number>;
  mapped_from: { source: string; raw_example: string }[];
};

export const genreState = $state<{
  tree: GenreTree | null;
  byId: Map<number, GenreNode>;
  version: number;
}>({
  tree: null,
  byId: new Map(),
  version: 0,
});

let pending: Promise<GenreTree> | null = null;

export function loadGenres(force = false): Promise<GenreTree> {
  if (genreState.tree && !force) return Promise.resolve(genreState.tree);
  pending ??= api
    .get<GenreTree>("/api/genres")
    .then((t) => {
      genreState.tree = t;
      genreState.byId = new Map(t.nodes.map((n) => [n.id, n]));
      genreState.version++;
      return t;
    })
    .finally(() => (pending = null));
  return pending;
}

/** Run a change, refresh the tree, tell other views (library lists) about it. */
export async function genreChange<T>(
  fn: () => Promise<T>,
  done?: string,
): Promise<T | undefined> {
  try {
    const r = await fn();
    await loadGenres(true);
    window.dispatchEvent(new CustomEvent("cratewise:values-edited"));
    if (done) toast(done);
    return r;
  } catch (e) {
    toast(errorText(e), { tone: "error" });
    return undefined;
  }
}

export function roots(tree: GenreTree): GenreNode[] {
  return tree.nodes.filter((n) => !n.parents.length);
}

/** One path from a top-level genre down to this one. */
export function pathOf(id: number, byId: Map<number, GenreNode>): GenreNode[] {
  const out: GenreNode[] = [];
  let n = byId.get(id);
  let guard = 0;
  while (n && guard++ < 50) {
    out.unshift(n);
    const p = [...n.parents].sort((a, b) =>
      (byId.get(a)?.name ?? "").localeCompare(byId.get(b)?.name ?? ""),
    )[0];
    n = p === undefined ? undefined : byId.get(p);
  }
  return out;
}

const fold = (s: string) =>
  s
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/&/g, " and ")
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim();

/** Genres matching typed text (name or alias; word prefix first), best first. */
export function searchGenres(
  tree: GenreTree,
  text: string,
  limit = 12,
): { node: GenreNode; via?: string }[] {
  const q = fold(text);
  if (!q) return [];
  const scored: { node: GenreNode; via?: string; score: number }[] = [];
  for (const n of tree.nodes) {
    let best = 0;
    let via: string | undefined;
    for (const [name, isAlias] of [
      [n.name, false],
      ...n.aliases.map((a) => [a, true] as const),
    ] as [string, boolean][]) {
      const f = fold(name);
      const s =
        f === q
          ? 4
          : f.startsWith(q)
            ? 3
            : f.split(" ").some((w) => w.startsWith(q))
              ? 2
              : f.includes(q)
                ? 1
                : 0;
      const adj = isAlias ? s - 0.5 : s;
      if (adj > best) {
        best = adj;
        via = isAlias ? name : undefined;
      }
    }
    if (best > 0)
      scored.push({
        node: n,
        via,
        score: best + Math.min(n.tracks, 1000) / 100000,
      });
  }
  return scored
    .sort((a, b) => b.score - a.score || a.node.name.localeCompare(b.node.name))
    .slice(0, limit);
}

export const SOURCE_NAMES: Record<string, string> = {
  user: "You",
  tag: "File tag",
  tempo: "Tempo hint",
  discogs: "Discogs",
  musicbrainz: "MusicBrainz",
  model: "Sound model",
};

/** Categorical slot for the i-th child of the current centre (fixed by entity order). */
export function seriesColor(i: number): string {
  return i < 8 ? `var(--series-${i + 1})` : "var(--series-other)";
}
