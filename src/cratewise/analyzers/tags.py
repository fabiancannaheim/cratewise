"""tags: artist, title, mix, album, label, year, genre, ISRC, BPM/key from tags …

Tags are normalized across formats (ID3 for MP3/AIFF/WAV, Vorbis comments for FLAC/OGG,
MP4 atoms for M4A, RIFF INFO for WAVs without ID3). If artist/title are missing, they
are taken from the file name and that is recorded in `extra.from_filename`.
Nothing is ever written to the file.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cratewise.analyzers.audiofile import open_audio
from cratewise.analyzers.riff import read_riff_info
from cratewise.analyzers.titles import (
    parse_filename,
    split_mix,
    strip_site_junk,
    strip_store_marker,
)
from cratewise.core.plugins import AnalysisContext, Analyzer, AnalyzerResult, registry


@dataclass
class RawTags:
    artist: str | None = None
    title: str | None = None
    subtitle: str | None = None  # some taggers put the mix here
    album: str | None = None
    album_artist: str | None = None
    label: str | None = None
    catalog_no: str | None = None
    date: str | None = None
    genre: str | None = None
    comment: str | None = None
    isrc: str | None = None
    bpm: str | None = None
    key: str | None = None
    remixer: str | None = None
    grouping: str | None = None
    track_no: str | None = None  # its place on the album: "3" or "3/12"
    disc_no: str | None = None
    has_artwork: bool = False
    source: str | None = None  # id3 / vorbis / mp4 / riff_info


def clean(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        value = value.decode("utf-8", "replace")
    if isinstance(value, list | tuple):
        parts = [p for p in (clean(v) for v in value) if p]
        return ", ".join(dict.fromkeys(parts)) or None
    text = str(value).replace("\x00", " ").strip()
    return text or None


# ---------------------------------------------------------------------- per format

_ID3_TXXX = {
    "label": ("label", "organization", "publisher"),
    "catalog_no": ("catalognumber", "catalog #", "catalog_number", "catalog", "catalogno"),
    "isrc": ("isrc",),
    "bpm": ("bpm",),
    "key": ("initialkey", "initial_key", "key"),
    "date": ("year", "date", "release_time"),
}


def read_id3(tags: Any) -> RawTags:
    def text(frame_id: str) -> str | None:
        frames = tags.getall(frame_id)
        if not frames:
            return None
        frame = frames[0]
        if frame_id == "TCON":
            return clean(list(frame.genres))
        return clean(list(frame.text))

    txxx = {f.desc.casefold(): clean(list(f.text)) for f in tags.getall("TXXX")}

    def from_txxx(field: str) -> str | None:
        return next((txxx[k] for k in _ID3_TXXX[field] if txxx.get(k)), None)

    comments = [c for c in tags.getall("COMM") if not c.desc.startswith("iTun")]
    comments.sort(key=lambda c: c.desc != "")
    date = next((d for d in (text("TDRC"), text("TDRL"), text("TDOR")) if d), None)
    return RawTags(
        artist=text("TPE1"),
        title=text("TIT2"),
        subtitle=text("TIT3"),
        album=text("TALB"),
        album_artist=text("TPE2"),
        label=text("TPUB") or from_txxx("label"),
        catalog_no=from_txxx("catalog_no"),
        date=date or from_txxx("date"),
        genre=text("TCON"),
        comment=clean(list(comments[0].text)) if comments else None,
        isrc=text("TSRC") or from_txxx("isrc"),
        bpm=text("TBPM") or from_txxx("bpm"),
        key=text("TKEY") or from_txxx("key"),
        remixer=text("TPE4"),
        grouping=text("TIT1"),
        track_no=text("TRCK"),
        disc_no=text("TPOS"),
        has_artwork=bool(tags.getall("APIC")),
        source="id3",
    )


def read_vorbis(f: Any) -> RawTags:
    tags = {k.lower(): v for k, v in (f.tags or {}).items()}

    def get(*names: str) -> str | None:
        return next((clean(tags[n]) for n in names if clean(tags.get(n))), None)

    artwork = bool(getattr(f, "pictures", None)) or "metadata_block_picture" in tags
    return RawTags(
        artist=get("artist"),
        title=get("title"),
        subtitle=get("subtitle", "version", "mixname"),
        album=get("album"),
        album_artist=get("albumartist", "album artist", "album_artist"),
        label=get("label", "organization", "publisher"),
        catalog_no=get("catalognumber", "catalog_number", "catalog #"),
        date=get("date", "year", "originaldate"),
        genre=get("genre"),
        comment=get("comment", "description"),
        isrc=get("isrc"),
        bpm=get("bpm", "tempo"),
        key=get("initialkey", "key"),
        remixer=get("remixer", "mixartist"),
        grouping=get("grouping", "contentgroup"),
        track_no=get("tracknumber", "track"),
        disc_no=get("discnumber", "disc"),
        has_artwork=artwork,
        source="vorbis",
    )


_MP4_FREEFORM = "----:com.apple.iTunes:"


def read_mp4(tags: Any) -> RawTags:
    lowered = {k.lower(): v for k, v in tags.items()}

    def get(*keys: str) -> str | None:
        for k in keys:
            v = lowered.get(k.lower())
            if v is not None and (c := clean(v)):
                return c
        return None

    def ff(*names: str) -> str | None:
        return get(*(_MP4_FREEFORM + n for n in names))

    def place(key: str) -> str | None:  # [(number, of how many)]
        v = lowered.get(key)
        return str(v[0][0]) if v and v[0] and v[0][0] else None

    tempo = lowered.get("tmpo")
    return RawTags(
        artist=get("©ART"),
        title=get("©nam"),
        subtitle=ff("SUBTITLE"),
        album=get("©alb"),
        album_artist=get("aART"),
        label=ff("LABEL", "PUBLISHER", "organization"),
        catalog_no=ff("CATALOGNUMBER", "CATALOG_NUMBER"),
        date=get("©day"),
        genre=get("©gen"),
        comment=get("©cmt"),
        isrc=ff("ISRC"),
        bpm=clean(tempo[0]) if tempo else ff("BPM"),
        key=ff("initialkey", "KEY"),
        remixer=ff("MIXARTIST", "REMIXER"),
        grouping=get("©grp"),
        track_no=place("trkn"),
        disc_no=place("disk"),
        has_artwork=bool(lowered.get("covr")),
        source="mp4",
    )


def read_raw_tags(f: Any, path: Path) -> RawTags:
    kind = type(f).__name__
    tags = f.tags
    if kind in ("FLAC", "OggVorbis", "OggOpus", "OggFLAC"):
        return read_vorbis(f)
    if kind in ("MP4", "EasyMP4"):
        return read_mp4(tags) if tags is not None else RawTags()
    if tags is not None and hasattr(tags, "getall"):
        return read_id3(tags)
    if kind == "WAVE":
        info = read_riff_info(path)
        if info:
            return RawTags(
                artist=info.get("artist"),
                title=info.get("title"),
                album=info.get("album"),
                genre=info.get("genre"),
                comment=info.get("comment"),
                date=info.get("date"),
                label=info.get("label"),
                source="riff_info",
            )
    return RawTags()


# ---------------------------------------------------------------------- interpretation

_YEAR = re.compile(r"(?<!\d)(1[89]\d\d|20\d\d)(?!\d)")


def parse_year(date: str | None) -> int | None:
    m = _YEAR.search(date or "")
    return int(m.group(1)) if m else None


def parse_bpm(text: str | None) -> float | None:
    if not text:
        return None
    try:
        value = float(text.replace(",", ".").split()[0])
    except ValueError:
        return None
    return round(value, 2) if 20 <= value <= 400 else None


def parse_place(text: str | None) -> int | None:
    """The number in "3", "03" or "3/12"."""
    m = re.match(r"\s*(\d{1,4})\s*(?:/|$)", text or "")
    return int(m.group(1)) or None if m else None


def normalize_isrc(text: str | None) -> str | None:
    code = re.sub(r"[^A-Za-z0-9]", "", text or "").upper()
    return code if re.fullmatch(r"[A-Z]{2}[A-Z0-9]{3}\d{7}", code) else None


class Tags(Analyzer):
    name = "tags"
    # 2: nested brackets, repeated mix, download-site junk in names; 3: place on the album
    version = 3
    cost = "cheap"
    depends_on = ("fileinfo",)
    # The `tag_*` columns are the tag layer (M11, D-035); core/values.py derives the shown
    # `artist`, `title`, … and `match_key` from them, so a rescan never overwrites the
    # user's own values.
    columns = (
        "tag_artist",
        "tag_title",
        "tag_mix",
        "tag_album",
        "album_artist",
        "tag_label",
        "tag_catalog_no",
        "tag_year",
        "genre_tag",
        "comment",
        "tag_isrc",
        "tag_bpm",
        "tag_key",
        "has_artwork",
    )

    def analyze(self, ctx: AnalysisContext) -> AnalyzerResult:
        raw = read_raw_tags(open_audio(ctx), ctx.path)
        extra: dict[str, Any] = {"tag_format": raw.source}

        title, store = strip_store_marker(raw.title) if raw.title else (None, None)
        title = strip_site_junk(title) if title else title
        if raw.title and title != raw.title:
            extra["raw_title"] = raw.title
        mix: str | None = None
        if title:
            title, mix = split_mix(title)
            if mix is None and raw.subtitle:
                # Only use the subtitle if it looks like a mix name ("Extended Mix").
                mix = split_mix(f"x ({raw.subtitle})")[1]
        artist = raw.artist
        missing = [n for n, v in (("artist", artist), ("title", title)) if not v]
        if missing:
            extra["missing_tags"] = missing

        name = parse_filename(Path(ctx.track.filename).stem)
        from_filename: list[str] = []
        if not artist and name.artist:
            artist = name.artist
            from_filename.append("artist")
        if not title and name.title:
            title, mix = name.title, mix or name.mix
            from_filename.append("title")
            if name.mix:
                from_filename.append("mix")
        if from_filename:
            extra["from_filename"] = from_filename
        if name.beatport_id:
            extra["beatport_id"] = name.beatport_id
        store = store or name.store
        if store:
            extra["store"] = store
        if no := parse_place(raw.track_no) or name.track_no:
            extra["track_no"] = no
        if disc := parse_place(raw.disc_no):
            extra["disc_no"] = disc
        for key in ("remixer", "grouping"):
            if value := getattr(raw, key):
                extra[key] = value
        if raw.isrc and not normalize_isrc(raw.isrc):
            extra["invalid_isrc"] = raw.isrc

        return AnalyzerResult(
            fields={
                "tag_artist": artist,
                "tag_title": title,
                "tag_mix": mix,
                "tag_album": raw.album,
                "album_artist": raw.album_artist,
                "tag_label": raw.label,
                "tag_catalog_no": raw.catalog_no,
                "tag_year": parse_year(raw.date),
                "genre_tag": raw.genre,
                "comment": raw.comment,
                "tag_isrc": normalize_isrc(raw.isrc),
                "tag_bpm": parse_bpm(raw.bpm),
                "tag_key": raw.key,
                "has_artwork": int(raw.has_artwork),
            },
            extra=extra,
        )


registry.register(Tags())
