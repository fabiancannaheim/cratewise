// Value layers (M11, D-035): what the file's tag says, your own value, values found
// elsewhere. The shown value is: yours > accepted suggestion > tag > found automatically.

export type FieldKind = "text" | "year" | "isrc";
export type FieldInfo = { field: string; label: string; kind: FieldKind };

export type FoundValue = {
  id: number;
  value: string;
  source: string;
  source_ref: string | null;
  confidence: number;
  status: "auto" | "review" | "accepted" | "rejected";
  url: string | null;
  fetched_at: string;
};

export type FieldLayer = FieldInfo & {
  shown: string | number | null;
  source: string;
  tag: string | number | null;
  tag_guessed: boolean;
  tag_junk: boolean;
  user: string | null;
  inherited: boolean;
  found: FoundValue[];
};

export type TrackFields = { fields: FieldLayer[]; copies: number[] };

export type Suggestion = {
  id: number;
  field: string;
  label: string;
  value: string;
  source: string;
  source_ref: string | null;
  confidence: number;
  url: string | null;
  quote: string | null;
  ref_filename: string | null;
  current: string | number | null;
  current_source: string;
  tag: string | number | null;
};

/** Not confirmed: the AI names a page, but Cratewise didn't find the quote there. */
export function unconfirmed(s: Suggestion): boolean {
  return s.source === "llm" && s.confidence < 0.5;
}

export type ReviewItem = {
  track_id: number;
  artist: string | null;
  title: string | null;
  mix: string | null;
  filename: string;
  rel_path: string | null;
  duration_s: number | null;
  has_artwork: number | null;
  suggestions: Suggestion[];
};

export type SourceCount = {
  source: string;
  n: number;
  tracks: number;
  review: number;
  latest: string;
};

const SOURCES: Record<string, string> = {
  tag: "Tag",
  user: "You",
  copy: "Other copy",
  musicbrainz: "MusicBrainz",
  discogs: "Discogs",
  llm: "AI web search",
};

export function sourceName(source: string): string {
  return SOURCES[source] ?? source;
}

/** Values the field editor may show as a hint ("ISRC looks like …"). */
export const PLACEHOLDER: Record<FieldKind, string> = {
  text: "",
  year: "e.g. 2014",
  isrc: "e.g. GBAYE0601498",
};

/** Tracks changed by an edit or a review decision: pages listen to reload. */
export const EDITED = "cratewise:values-edited";
export function announceEdit(): void {
  window.dispatchEvent(new CustomEvent(EDITED));
}
