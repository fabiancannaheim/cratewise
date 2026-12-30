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
  own: number; // of `tracks`, by my own word
  known: boolean; // others use its name too
  created_by: "seed" | "user";
  bag: boolean; // the user packed their music into it
};

export type GenreTree = { nodes: GenreNode[]; total: number; no_genre: number };

/** How well a song fits: a typical example, just about, or close but not it. */
export type GenreFit = "core" | "borderline" | "near";

export type TrackGenreInfo = {
  genres: {
    id: number;
    name: string;
    path: string[];
    /** Only for the user's own answer. */
    fit?: GenreFit | null;
    /** The song lies between two genres: how much of it is this one. */
    share?: number | null;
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
  rejected: { id: number; name: string; fit: GenreFit | null }[];
  tag: string | null;
  /** What the world calls it, word for word. */
  public: { source: string; raw: string; genres: { id: number; name: string }[] }[];
};

/** The map: what songs are called, only my word lit up, or what the world calls them. */
export type Ears = "all" | "mine" | "world" | "compare";
export type Side = { id: number; name: string };
export type Compared = {
  same: number;
  close: number;
  different: number;
  only_mine: number;
  flows: { mine: Side; world: Side; songs: number; kind: "same" | "close" | "different" }[];
};

export type Unmapped = {
  raw: string;
  norm: string;
  source: string;
  tracks: number;
  examples: {
    id: number;
    artist: string | null;
    title: string | null;
    mix: string | null;
    duration_s: number | null;
    has_artwork: number;
  }[];
  suggestions: { kind: "split" | "similar" | "wider"; ids: number[]; names: string[] }[];
};

/** Where others find a genre: said by me, by its name, or only suggested. */
export type GenreAddress = {
  kind: "same" | "kind_of" | "mix" | "mine" | null;
  names: string[];
  by: "you" | "name" | null;
  hint: { kind: "kind_of" | "mix"; names: string[]; songs: number; of: number } | null;
  world: { id: number; name: string; songs: number }[];
};

export type GenreDetail = {
  address: GenreAddress;
  id: number;
  name: string;
  description: string | null;
  paths: string[][];
  aliases: string[];
  sources: Record<string, number>;
  mapped_from: { source: string; raw_example: string }[];
  links: {
    id: number;
    name: string;
    kind: "influenced" | "confused";
    way: "both" | "from" | "to";
    note: string | null;
  }[];
  fits: Partial<Record<GenreFit, number>>;
  /** Where it comes from, as Wikidata tells it. */
  reference: {
    since: number | null;
    country: string[];
    from: string[];
    url: string;
  } | null;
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

/** One change of the tree, newest first in its history. */
export type GenreStep = {
  id: number;
  what: string;
  at: string;
  songs: number;
  undone: boolean;
  is_undo: boolean;
};

/** Take a change of the tree back. Taking back is a change too: its Undo brings it again. */
export function undoGenreStep(id: number): Promise<unknown> {
  return genreChange(
    () =>
      api.post<{ step: number; what: string }>(
        `/api/genres/history/${id}/undo`,
        {},
      ),
    "Undone.",
  );
}

/** Run a change, refresh the tree, tell other views (library lists) about it. With `done`,
 * say so and offer to undo it. */
export async function genreChange<T>(
  fn: () => Promise<T>,
  done?: string | ((r: T) => string),
): Promise<T | undefined> {
  try {
    const r = await fn();
    await loadGenres(true);
    window.dispatchEvent(new CustomEvent("cratewise:values-edited"));
    if (done) {
      const step = (r as { step?: number } | null)?.step;
      toast(typeof done === "string" ? done : done(r), {
        action: step
          ? { label: "Undo", run: () => void undoGenreStep(step) }
          : undefined,
      });
    }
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
  library: "Your library",
  assistant: "Your AI assistant",
};

/** Why a genre is suggested, in a few words. */
export function whyGenre(s: { source: string; raw_name?: string | null }): string {
  if (s.source === "tempo") return "the tempo fits";
  if (s.source === "model") return "sounds like it";
  if (s.source === "assistant") return "your AI assistant thinks so";
  const why: Record<string, string> = {
    copy: "your other copy is",
    album: "the album is",
    artist: "this artist mostly is",
    label: "this label mostly is",
    sound: "sounds like yours",
    answers: "going by your answers",
  };
  return why[s.raw_name ?? ""] ?? SOURCE_NAMES[s.source] ?? s.source;
}

/** Categorical slot for the i-th child of the current centre (fixed by entity order). */
export function seriesColor(i: number): string {
  // Below 0: right under the umbrella, in no family of its own.
  return i >= 0 && i < 8 ? `var(--series-${i + 1})` : "var(--series-other)";
}

function above(id: number, byId: Map<number, GenreNode>, seen = new Set<number>()): number[] {
  for (const p of byId.get(id)?.parents ?? [])
    if (!seen.has(p)) {
      seen.add(p);
      above(p, byId, seen);
    }
  return [...seen];
}

/** Colour families for genre maps: normally the top-level genres. A top-level genre
 * holding most of the library (like "Electronic") is an umbrella instead: its children
 * become the families, so the map isn't one colour. The 8 biggest families get the
 * series colours (assigned by id among them, so they don't swap when counts shift a
 * little); the rest share "other". Umbrellas get slot -1 (neutral). */
export function familySlots(tree: GenreTree, byId: Map<number, GenreNode>): Map<number, number> {
  // The user's own bags (D-132) are the families. One that others were taken out of is the umbrella.
  const bags = tree.nodes.filter((n) => n.bag);
  if (bags.length) {
    const umbrella = new Set(bags.flatMap((b) => above(b.id, byId)));
    const own = bags.filter((b) => !umbrella.has(b.id));
    const top = [...own].sort((a, b) => b.tracks - a.tracks || a.id - b.id).slice(0, 8);
    const hue = new Map([...top].sort((a, b) => a.id - b.id).map((f, i) => [f.id, i]));
    return new Map(bags.map((b) => [b.id, umbrella.has(b.id) ? -1 : (hue.get(b.id) ?? 8)]));
  }
  const withGenre = Math.max(1, tree.total - tree.no_genre);
  const roots = tree.nodes.filter((n) => !n.parents.length && n.tracks > 0);
  const out = new Map<number, number>();
  const families: GenreNode[] = [];
  for (const r of roots) {
    const kids = r.children.map((c) => byId.get(c)).filter((c): c is GenreNode => !!c && c.tracks > 0);
    if (r.tracks / withGenre > 0.5 && kids.length >= 2) {
      out.set(r.id, -1);
      families.push(...kids);
    } else families.push(r);
  }
  const unique = [...new Map(families.map((f) => [f.id, f])).values()];
  const top = [...unique].sort((a, b) => b.tracks - a.tracks || a.id - b.id).slice(0, 8);
  const hue = new Map([...top].sort((a, b) => a.id - b.id).map((f, i) => [f.id, i]));
  for (const f of unique) out.set(f.id, hue.get(f.id) ?? 8);
  return out;
}

/** The colour slot of any genre: its family's (first path), -1 neutral, 8 other. */
/** The family a genre belongs to in charts, if it has one. */
export function familyOf(id: number, slots: Map<number, number>, byId: Map<number, GenreNode>): GenreNode | undefined {
  return pathOf(id, byId).findLast((g) => (slots.get(g.id) ?? -1) >= 0);
}

export function slotOf(id: number, slots: Map<number, number>, byId: Map<number, GenreNode>): number {
  const path = pathOf(id, byId);
  for (let i = path.length - 1; i >= 0; i--) {
    const s = slots.get(path[i].id);
    if (s !== undefined && (s >= 0 || i === 0)) return s;
  }
  return 8;
}
