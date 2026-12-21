"""Text normalization for matching tracks by metadata (docs/CLEANUP.md -> match_key).

Used for duplicate detection now and Spotify playlist matching later (D-014), so the
same song written slightly differently ends up with the same key:
"Björk feat. X - Jóga (Original Mix)" and "bjork - Joga" both give "bjork|joga|original".
Different mixes stay different: "Extended Mix" never equals "Radio Edit".
"""

from __future__ import annotations

import re
import unicodedata

_FEAT = re.compile(r"[\(\[]?\b(?:feat|ft|featuring)\b\.?.*?(?:[\)\]]|$)", re.IGNORECASE)
_ARTIST_SPLIT = re.compile(r"\s*(?:,|&|;|/|\+|\band\b|\bx\b|\bvs\.?)\s*", re.IGNORECASE)
_NON_WORD = re.compile(r"[^\w]+")
_SPACES = re.compile(r"\s+")


# Letters that NFKD doesn't split into "base letter + accent".
_TRANSLIT = str.maketrans(
    {"ø": "o", "Ø": "o", "æ": "ae", "Æ": "ae", "œ": "oe", "Œ": "oe", "đ": "d", "Đ": "d",
     "ł": "l", "Ł": "l", "þ": "th", "Þ": "th", "ı": "i"}  # noqa: RUF001
)  # fmt: skip


def fold(text: str) -> str:
    """Lowercase, without accents, punctuation or extra spaces."""
    decomposed = unicodedata.normalize("NFKD", text.translate(_TRANSLIT))
    no_marks = "".join(c for c in decomposed if not unicodedata.combining(c))
    words = _NON_WORD.sub(" ", no_marks.casefold().replace("_", " "))
    return _SPACES.sub(" ", words).strip()


def strip_featuring(text: str) -> str:
    return _FEAT.sub(" ", text)


def normalize_artist(artist: str) -> str:
    """Featured artists dropped; several main artists sorted ("B & A" == "A, B")."""
    parts = [fold(p) for p in _ARTIST_SPLIT.split(strip_featuring(artist))]
    parts = [p.removeprefix("the ") for p in parts if p]
    return " ".join(sorted(set(parts)))


def normalize_title(title: str) -> str:
    return fold(strip_featuring(title)).removeprefix("the ")


def normalize_mix(mix: str | None) -> str:
    """'' / 'Original' / 'Original Mix' -> 'original'; 'Extended Mix' -> 'extended'."""
    m = fold(mix or "")
    if m.endswith(" mix") and m != "mix":
        m = m[: -len(" mix")]
    return m or "original"


def match_key(artist: str | None, title: str | None, mix: str | None) -> str | None:
    """`artist|title|mix`, or None if artist or title is unknown (too risky to match)."""
    a = normalize_artist(artist or "")
    t = normalize_title(title or "")
    if not a or not t:
        return None
    return f"{a}|{t}|{normalize_mix(mix)}"
