"""Pure text helpers: split the mix from a title, and parse file names.

Examples from real libraries:
    "Longitude (Original Mix) *Beatport*"    -> title "Longitude", mix "Original Mix"
    "Friends (Detroit Swindle Remix)"        -> title "Friends", mix "Detroit Swindle Remix"
    "Bridges (feat. Maurits Colijn)"         -> unchanged: "feat." is not a mix
    "13671803_Overtone Earth_(KlangDruide Remix).wav"
        -> Beatport id 13671803, title "Overtone Earth", mix "KlangDruide Remix"
    "01 - Artist - Title (Extended Mix).mp3" -> track 1, "Artist", "Title", "Extended Mix"
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_MIX_WORDS = re.compile(
    r"\b(?:mix|remix|rmx|edit|re-?edit|dub|version|rework|bootleg|vip|instrumental|"
    r"original|edition|remaster(?:ed)?|extended|radio|club|reprise|flip|interpretation|"
    r"remake|acapella|a cappella|live|refix|rerub|blend|treatment|remode)\b",
    re.IGNORECASE,
)
MIX_WORDS = _MIX_WORDS  # words that mark a mix/version name
_FEAT_START = re.compile(r"^\s*(?:feat|ft|featuring)\b", re.IGNORECASE)
_STORE_MARK = re.compile(
    r"\s*[*_\"]\s*(?P<store>beatport|bandcamp|traxsource)\s*[*_\"]\s*$", re.IGNORECASE
)
_BEATPORT_FILE = re.compile(r"^(?P<id>\d{4,})_(?P<title>.+?)_\((?P<mix>.+)\)$")
# "Title my-free-mp3s.com", "Title [www.example.net]": download-site leftovers.
_SITE_JUNK = re.compile(
    r"\s*[\[(]?\b(?:www\.)?[\w-]+\.(?:com|net|org|ru|info|biz|cc|to|me|io|eu|fm|su|ws)\b"
    r"[\])]?\s*$",
    re.IGNORECASE,
)
_DASH = re.compile(r"\s+[-–—]\s+")  # noqa: RUF001 - en/em dashes are intended
_TRACK_NO = re.compile(r"^(?P<no>(?:\d{1,2}-)?\d{1,3})[\s._-]+")


def strip_store_marker(title: str) -> tuple[str, str | None]:
    """'Title *Beatport*' -> ('Title', 'beatport')."""
    m = _STORE_MARK.search(title)
    if not m:
        return title, None
    return title[: m.start()].rstrip(), m.group("store").lower()


def strip_site_junk(text: str) -> str:
    """'Subtly my-free-mp3s.com' -> 'Subtly'."""
    return _SITE_JUNK.sub("", text).strip()


def _trailing_group(title: str) -> tuple[str, str] | None:
    """('Lies', 'E.T.H (Italy) Remix') for 'Lies (E.T.H (Italy) Remix)': brackets may nest."""
    t = title.rstrip()
    if not t or t[-1] not in ")]":
        return None
    depth = 0
    for i in range(len(t) - 1, -1, -1):
        if t[i] in ")]":
            depth += 1
        elif t[i] in "([":
            depth -= 1
            if depth == 0:
                return t[:i], t[i + 1 : -1]
    return None


def split_mix(title: str) -> tuple[str, str | None]:
    """Split a trailing '(… Mix)' / '[… Remix]' from a title.

    A repeated group ('Piragua (Original) (Original)') is removed once more.
    """
    found = _trailing_group(title)
    if found is None:
        return title, None
    head, group = found[0].rstrip(" _-"), found[1].strip()
    if not head.strip() or _FEAT_START.match(group) or not _MIX_WORDS.search(group):
        return title, None
    again = _trailing_group(head)
    if again is not None and again[1].strip().casefold() == group.casefold():
        head = again[0].rstrip(" _-")
    return head.strip(), group


@dataclass(frozen=True)
class FilenameInfo:
    artist: str | None = None
    title: str | None = None
    mix: str | None = None
    track_no: int | None = None
    beatport_id: str | None = None
    store: str | None = None


def parse_filename(stem: str) -> FilenameInfo:
    """Best-effort artist/title/mix from a file name without extension."""
    s = strip_site_junk(stem.strip())
    m = _BEATPORT_FILE.match(s)
    if m:
        return FilenameInfo(
            title=m.group("title").strip(),
            mix=m.group("mix").strip(),
            beatport_id=m.group("id"),
            store="beatport",
        )
    s, store = strip_store_marker(s)
    if " " not in s and "_" in s:
        s = s.replace("_", " ")

    parts = _DASH.split(s)
    track_no: int | None = None
    if len(parts) > 1 and parts[0].isdigit():
        track_no, parts = int(parts[0]), parts[1:]  # "01 - Artist - Title"
    if len(parts) == 1 or _leading_zero_number(parts[0]):
        # "01 Title" / "1-02 Title" / "02 Artist - Title". A plain "808 State - Pacific"
        # keeps its number because it has no leading zero.
        n = _TRACK_NO.match(parts[0])
        if n and n.end() < len(parts[0]):
            track_no = int(n.group("no").split("-")[-1])
            parts[0] = parts[0][n.end() :]

    artist: str | None = None
    if len(parts) >= 2:
        artist, rest = parts[0].strip(), " - ".join(parts[1:]).strip()
    else:
        rest = parts[0].strip()
    title, mix = split_mix(rest)
    return FilenameInfo(
        artist=artist or None,
        title=title or None,
        mix=mix,
        track_no=track_no,
        store=store,
    )


def _leading_zero_number(text: str) -> bool:
    return bool(re.match(r"^(?:0\d|\d-\d\d)", text))
