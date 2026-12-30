"""Label, catalogue number, year and styles from Discogs' monthly data (M14, D-048).

Discogs gives its whole database away once a month (CC0). The releases are one file of about
11 GB. It is read while it downloads and never stored: only releases with a track the user
owns are kept. Nothing about the user's library is sent; Discogs only sees a download.

The pass is built for speed (about 19 million releases): a plain text search for the user's
titles first, then for the artists, and only what's left is parsed and compared properly.
"""

from __future__ import annotations

import json
import queue
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from collections import defaultdict
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from xml.etree import ElementTree
from xml.sax.saxutils import escape

from cratewise import __version__
from cratewise.analyzers.titles import split_mix
from cratewise.core import genres, new_releases, values
from cratewise.core.matching import artist_names, fold, normalize_title
from cratewise.core.online import log_request
from cratewise.core.playlist_match import durations_agree, version_of
from cratewise.db import transaction, utc_now

# No contact address: a plain file download needs none.
USER_AGENT = f"Cratewise/{__version__}"
BASE_URL = "https://data.discogs.com/"
SOURCE = "discogs"
CHUNK = 1 << 20
AHEAD = 8  # chunks downloaded in advance
TIMEOUT_S = 60
MAX_TRIES = 8  # in a row without a single new byte
WAIT_S = 5.0
_NAME = re.compile(r"discogs_(\d{8})_releases\.xml\.gz")
_BASE = r"[\(\[]?[^<\(\[]*"  # a title up to the first bracket: "Drift (Dub)" -> "Drift "
_TITLE = re.compile(f"<title>({_BASE})")
_ARTIST = re.compile(r"<(?:name|anv)>([^<]+)")
_NUMBER = re.compile(r"\s\(\d+\)$")  # "Aurora (3)": the third artist of that name
END = "</release>"


class DiscogsError(Exception):
    """A problem worded for the user."""


@dataclass(frozen=True)
class Dump:
    name: str  # 20261201
    url: str


# ------------------------------------------------------------------------ download


def _open(url: str, start: int = 0) -> Any:
    headers = {"User-Agent": USER_AGENT}
    if start:
        headers["Range"] = f"bytes={start}-"
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=TIMEOUT_S)


def latest_dump(today: date | None = None) -> Dump:
    """The newest month whose releases file is there."""
    year = (today or date.today()).year
    try:
        for y in (year, year - 1):
            with _open(f"{BASE_URL}?prefix=data/{y}/") as resp:
                names = _NAME.findall(resp.read().decode("utf-8", "replace"))
            if names:
                name = max(names)
                path = f"data/{y}/discogs_{name}_releases.xml.gz"
                return Dump(name, f"{BASE_URL}?download={urllib.parse.quote(path, safe='')}")
    except (urllib.error.URLError, OSError) as e:
        reason = getattr(e, "reason", e)
        raise DiscogsError(
            f"Can't reach data.discogs.com ({reason}). Check the internet connection."
        ) from e
    raise DiscogsError("data.discogs.com has no monthly data right now. Try again later.")


def download(url: str, sleep: Callable[[float], Any] = time.sleep) -> Iterator[tuple[bytes, int]]:
    """(piece, size of the whole file). A broken connection goes on where it stopped."""
    got = total = tries = 0
    while True:
        try:
            with _open(url, got) as resp:
                if got and resp.status != 206:
                    raise DiscogsError("The download broke off and can't be continued.")
                total = total or int(resp.headers.get("Content-Length") or 0)
                while piece := resp.read(CHUNK):
                    got += len(piece)
                    tries = 0
                    yield piece, total
            if got >= total:
                return
            raise ConnectionError("the connection closed early")
        except (urllib.error.URLError, OSError) as e:
            tries += 1
            if tries >= MAX_TRIES:
                raise DiscogsError(f"The download from Discogs keeps breaking off ({e}).") from e
            sleep(min(60.0, WAIT_S * tries))


def _ahead(pieces: Iterator[tuple[bytes, int]], stop: threading.Event) -> Iterator[Any]:
    """Download in a thread, a few pieces ahead of the reading."""
    q: queue.Queue[Any] = queue.Queue(AHEAD)

    def put(item: Any) -> bool:
        while not stop.is_set():
            try:
                q.put(item, timeout=0.5)
                return True
            except queue.Full:
                continue
        return False

    def work() -> None:
        try:
            for p in pieces:
                if not put(p):
                    return
            put(None)
        except BaseException as e:
            put(e)

    threading.Thread(target=work, name="cw-discogs", daemon=True).start()
    while (item := q.get()) is not None:
        if isinstance(item, BaseException):
            raise item
        yield item


def release_texts(pieces: Iterator[tuple[bytes, int]]) -> Iterator[tuple[str, int, int]]:
    """(text with whole releases, bytes read, bytes in all) from the gzip stream."""
    unzip = zlib.decompressobj(31)
    rest = b""
    done = 0
    end = END.encode()
    try:
        for piece, total in pieces:
            done += len(piece)
            data = unzip.decompress(piece)
            while unzip.eof and unzip.unused_data:  # several gzip parts in one file
                left = unzip.unused_data
                unzip = zlib.decompressobj(31)
                data += unzip.decompress(left)
            data = rest + data
            cut = data.rfind(end)
            if cut < 0:
                rest = data
                yield "", done, total
                continue
            cut += len(end)
            rest = data[cut:]
            yield data[:cut].decode("utf-8", "replace"), done, total
    except zlib.error as e:
        raise DiscogsError(f"The data from Discogs is damaged ({e}). Try again later.") from e
    if not unzip.eof:
        raise DiscogsError("The data from Discogs ended too early. Try again later.")


# ------------------------------------------------------------------------ matching


@dataclass
class Own:
    """One of the user's tracks."""

    id: int
    title: str
    version: str
    artists: frozenset[str]
    duration: float | None
    label: str
    catalog_no: str
    album: str


@dataclass
class Found:
    rank: tuple[Any, ...]
    release_id: int
    data: dict[str, Any]


@dataclass
class Wanted:
    tracks: dict[str, list[Own]] = field(default_factory=lambda: defaultdict(list))
    names: dict[int, tuple[Any, ...]] = field(default_factory=dict)  # artist, title, mix
    titles: set[str] = field(default_factory=set)  # as they may stand in the file
    artists: set[str] = field(default_factory=set)


def _lower(text: str) -> str:
    """Lower case with plain apostrophes, never longer than before: the Turkish capital I
    with a dot (0x130) is the only letter whose small form is two characters."""
    for odd in (0x2019, 0x2018, 0xB4):
        text = text.replace(chr(odd), "'")
    return text.replace(chr(0x130), "i").lower()


def _plain(text: str) -> str:
    return _lower(text).strip()


def _base(title: str) -> str:
    """The title without anything in brackets."""
    m = re.match(_BASE, title)
    return m[0].strip() if m else ""


def _spellings(text: str) -> set[str]:
    """How a name may be written in the file (XML, lower case)."""
    p = _plain(text)
    return {s for s in (escape(p), escape(fold(text)), escape(p, {"'": "&apos;"})) if s}


def wanted(conn: sqlite3.Connection) -> Wanted:
    w = Wanted()
    for r in conn.execute(
        "SELECT id, artist, title, mix, album, label, catalog_no, duration_s FROM tracks"
        " WHERE status = 'present'"
    ):
        if values.is_junk("artist", r["artist"]) or values.is_junk("title", r["title"]):
            continue
        title, mix = r["title"], r["mix"]
        if not mix:
            title, mix = split_mix(title)
        key = normalize_title(title)
        names = artist_names(r["artist"])[1]
        if not key or not names:
            continue
        w.names[r["id"]] = (r["artist"], r["title"], r["mix"])
        w.tracks[key].append(
            Own(r["id"], key, version_of(mix), names, r["duration_s"], fold(r["label"] or ""),
                _code(r["catalog_no"]), fold(r["album"] or ""))
        )  # fmt: skip
        bases = _spellings(_base(title))
        w.titles |= bases | {b + " " for b in bases}
        for part in re.split(r"\s*(?:,|&|;|/|\+|\bx\b|\bvs\.?|\bfeat\.?|\bft\.?)\s*", r["artist"]):
            bare = re.sub(r"^the\s+", "", part, flags=re.IGNORECASE)
            w.artists |= _spellings(bare) | _spellings("The " + bare)
        w.artists |= _spellings(r["artist"])
    return w


def _code(text: str | None) -> str:
    return re.sub(r"[\W_]+", "", text or "").casefold()


def candidates(text: str, w: Wanted, low: str | None = None) -> Iterator[str]:
    """The releases in this text that name one of the user's titles and artists."""
    low = low or _lower(text)  # same length as `text`, so positions fit both
    hits = w.titles.intersection(_TITLE.findall(low))
    ends = 0
    for m in _TITLE.finditer(low) if hits else ():
        if m[1] not in hits or m.start() < ends:
            continue
        start = low.rfind("<release ", 0, m.start())
        ends = low.find(END, m.start()) + len(END)
        names = (_NUMBER.sub("", a[1]).strip() for a in _ARTIST.finditer(low, start, ends))
        if start >= 0 and any(n in w.artists for n in names):
            yield text[start:ends]


def _seconds(text: str | None) -> float | None:
    parts = (text or "").strip().split(":")
    if not 2 <= len(parts) <= 3 or not all(p.isdigit() for p in parts):
        return None
    total = 0.0
    for p in parts:
        total = total * 60 + int(p)
    return total or None


def _names(node: ElementTree.Element | None) -> list[str]:
    if node is None:
        return []
    return [_NUMBER.sub("", (a.findtext("name") or "").strip()) for a in node.findall("artist")]


def compare(text: str, w: Wanted) -> Iterator[tuple[Own, Found]]:
    """The user's tracks on this release. Artist, title and version must agree: a remix is
    never taken for the original."""
    try:
        rel = ElementTree.fromstring(text)
    except ElementTree.ParseError:
        return
    release_id = int(rel.get("id") or 0)
    heads = _names(rel.find("artists"))
    various = any(fold(a) == "various" for a in heads)
    formats = {d.text or "" for d in rel.iterfind("formats/format/descriptions/description")}
    labels = [
        ((x.get("name") or "").strip(), (x.get("catno") or "").strip())
        for x in rel.iterfind("labels/label")
    ]
    labels = [(_NUMBER.sub("", n), "" if c.casefold() == "none" else c) for n, c in labels if n]
    year = (rel.findtext("released") or "")[:4]
    title = (rel.findtext("title") or "").strip()
    data: dict[str, Any] = {
        "title": title,
        "artist": ", ".join(heads),
        "label": labels[0][0] if labels else "",
        "catalog_no": labels[0][1] if labels else "",
        "year": year if year.isdigit() and year > "1900" else "",
        "styles": [s.text for s in rel.iterfind("styles/style") if s.text],
        "country": rel.findtext("country") or "",
        "format": ", ".join(sorted({f.get("name") or "" for f in rel.iterfind("formats/format")})),
    }
    if fold(data["label"]).startswith("not on label"):
        data["label"] = data["catalog_no"] = ""
    compilation = various or bool(formats & {"Compilation", "Mixed", "Sampler", "Promo"})
    unofficial = "Unofficial Release" in formats
    for node in rel.iterfind("tracklist/track"):
        name, mix = split_mix((node.findtext("title") or "").strip())
        own = w.tracks.get(normalize_title(name))
        if not own:
            continue
        credits = _names(node.find("artists")) or ([] if various else heads)
        artists: set[str] = set()
        for a in credits:
            artists |= artist_names(a)[1]
        length = _seconds(node.findtext("duration"))
        for t in own:
            if version_of(mix) != t.version or not artists & t.artists:
                continue
            fits = [
                (n, c) for n, c in labels
                if (t.catalog_no and _code(c) == t.catalog_no) or (t.label and fold(n) == t.label)
            ]  # fmt: skip
            chosen = dict(data)
            if fits:
                chosen["label"], chosen["catalog_no"] = fits[0]
            rank = (
                not (t.catalog_no and any(_code(c) == t.catalog_no for _, c in labels)),
                not fits,
                not (t.album and fold(title) == t.album),
                unofficial,
                compilation,
                not durations_agree(length, t.duration),
                year if year.isdigit() and year > "1900" else "9999",
                release_id,
            )
            yield t, Found(rank, release_id, {**chosen, "track": node.findtext("title") or ""})


# ------------------------------------------------------------------------ the job


def run(
    conn: sqlite3.Connection,
    progress: Callable[[int, int], None],
    checkpoint: Callable[[], None],
) -> dict[str, Any]:
    """One pass over the newest monthly data. Nothing is written before all of it was read."""
    w = wanted(conn)
    if not w.tracks:
        raise DiscogsError("No tracks with artist and title yet. Scan and analyze first.")
    dump = latest_dump()
    started = time.monotonic()
    log_request(conn, SOURCE, f"monthly data {dump.name}", None, None, 0)
    best: dict[int, Found] = {}
    fresh = new_releases.Collector(conn, w, int(dump.name[:4]))
    stop = threading.Event()
    total = 0
    try:
        for text, done, total in release_texts(_ahead(download(dump.url), stop)):
            low = _lower(text)
            fresh.see(text, low)
            for release in candidates(text, w, low):
                for t, found in compare(release, w):
                    if t.id not in best or found.rank < best[t.id].rank:
                        best[t.id] = found
            progress(done, total)
            checkpoint()
    finally:
        stop.set()
    new = fresh.best()
    with transaction(conn):
        save(conn, dump.name, best, w.names)
        new_releases.save(conn, new, fresh.since)
    tracks = sum(len(v) for v in w.tracks.values())
    return {
        "dump": dump.name, "tracks": tracks, "found": len(best), "new": len(new), "bytes": total,
        "seconds": round(time.monotonic() - started),
    }  # fmt: skip


def save(
    conn: sqlite3.Connection, dump: str, best: dict[int, Found], names: dict[int, tuple[Any, ...]]
) -> None:
    """Replace what an earlier month found. Values the user decided on stay (R2). A track that
    was renamed or removed while the data was read is skipped."""
    now = utc_now()
    with transaction(conn):
        now_named = {r[0]: tuple(r[1:]) for r in conn.execute(
            "SELECT id, artist, title, mix FROM tracks")}  # fmt: skip
        before = {r[0] for r in conn.execute("SELECT track_id FROM discogs_matches")}
        conn.execute(
            "DELETE FROM track_values WHERE source = ? AND status IN ('auto', 'review')", (SOURCE,)
        )
        conn.execute("DELETE FROM discogs_matches")
        for tid, f in best.items():
            if tid not in now_named or now_named[tid] != names[tid]:
                continue
            conn.execute(
                "INSERT INTO discogs_matches (track_id, release_id, dump, data, found_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (tid, f.release_id, dump, json.dumps(f.data, ensure_ascii=False), now),
            )
            url = f"https://www.discogs.com/release/{f.release_id}"
            shown = {k: f.data[k] for k in ("label", "catalog_no", "year")} | {
                "album": f.data["title"]
            }
            for name, value in shown.items():
                try:
                    values.add_found(
                        conn, tid, name, value, SOURCE, "auto", 0.9,
                        source_ref=str(f.release_id), url=url,
                    )  # fmt: skip
                except values.BadValue:
                    continue
        touched = before | set(best)
        values.refresh_shown(conn, touched)
        genres.recompute(conn, touched)
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES ('discogs_dump', ?)", (dump,)
        )


def status(conn: sqlite3.Connection) -> dict[str, Any]:
    row = conn.execute("SELECT value FROM settings WHERE key = 'discogs_dump'").fetchone()
    (found,) = conn.execute(
        "SELECT COUNT(*) FROM discogs_matches d JOIN tracks t ON t.id = d.track_id"
        " WHERE t.status = 'present'"
    ).fetchone()
    (tracks,) = conn.execute("SELECT COUNT(*) FROM tracks WHERE status = 'present'").fetchone()
    return {"dump": row[0] if row else None, "found": found, "tracks": tracks}


def forget(conn: sqlite3.Connection) -> None:
    """Remove everything Discogs brought, except values the user accepted."""
    with transaction(conn):
        ids = [r[0] for r in conn.execute("SELECT track_id FROM discogs_matches")]
        conn.execute("DELETE FROM discogs_matches")
        conn.execute("DELETE FROM settings WHERE key = 'discogs_dump'")
        new_releases.forget(conn)
        conn.execute(
            "DELETE FROM track_values WHERE source = ? AND status IN ('auto', 'review')", (SOURCE,)
        )
        values.refresh_shown(conn, ids)
        genres.recompute(conn, ids)
