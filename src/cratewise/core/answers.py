"""What the user said about songs, kept for good (D-114).

Genres (yes and no), labels, corrected details and comparisons hang on a song's row in the
database, and that row goes when its folder is forgotten. So they are put aside first
(`put_aside`), together with what identifies the song: the file's hash and its sound. When the
song turns up again, in any folder and under any name, they return (`bring_back`).

The file for another library (`export`, `load`) is the same thing written as readable JSON,
plus the genre tree, the meaning of foreign genre names, the labels and the own questions. It
holds artist, title and sound, never a path. It is read as untrusted data.

An answer given in the meantime always wins over one that returns.
"""

from __future__ import annotations

import base64
import binascii
import json
import sqlite3
from collections import defaultdict
from collections.abc import Callable, Iterable
from typing import Annotated, Any, Literal

import numpy as np
from pydantic import BaseModel, Field, ValidationError, model_validator

from cratewise.core import ear, genre_address, genres, labels, values
from cratewise.core.duplicates import Candidate, audio_pairs, durations_close, load_candidates
from cratewise.core.genre_seed import TREE
from cratewise.core.matching import fold
from cratewise.db import transaction, utc_now

FORMAT, VERSION = "cratewise-answers", 1
MAX_BYTES = 300 * 1024 * 1024
USER = "user"


class AnswersError(ValueError):
    """The file can't be used; the text says why."""


# ------------------------------------------------------------------------ put aside


_ANSWERED = """
    SELECT track_id FROM track_genres WHERE source = 'user'
    UNION SELECT track_id FROM track_labels WHERE source = 'user'
    UNION SELECT track_id FROM track_values WHERE source = 'user' AND value IS NOT NULL
"""


def put_aside(conn: sqlite3.Connection, root_id: int | None = None) -> int:
    """Copy the answers on a folder's songs (None: all songs) to the waiting ones. Returns how
    many songs have some. Part of the caller's transaction, which then forgets the folder."""
    here = "SELECT id FROM tracks" + ("" if root_id is None else f" WHERE root_id = {int(root_id)}")
    compared = f"SELECT * FROM comparisons WHERE left_id IN ({here}) OR right_id IN ({here})"
    with transaction(conn):
        # Both songs of a comparison, also one that stays.
        conn.execute(
            "INSERT INTO kept_songs (track_id, artist, title, mix, match_key, isrc, duration_s,"
            " content_hash, fingerprint) SELECT id, artist, title, mix, match_key, isrc,"
            f" duration_s, content_hash, fingerprint FROM tracks WHERE (id IN ({_ANSWERED})"
            f" AND id IN ({here}) OR id IN (SELECT left_id FROM ({compared})"
            f" UNION SELECT right_id FROM ({compared})))"
            " AND id NOT IN (SELECT track_id FROM kept_songs WHERE track_id IS NOT NULL)"
            " ORDER BY id"
        )
        for column, what in (
            ("genre_id", "genre_id, x.status, x.created_at, x.fit, x.share FROM track_genres"),
            ("label_id", "label_id, x.status, x.created_at, NULL, NULL FROM track_labels"),
            (
                "field",
                "field, x.value, coalesce(x.decided_at, x.fetched_at), NULL, NULL"
                " FROM track_values",
            ),
        ):
            conn.execute(
                f"INSERT OR IGNORE INTO kept_answers (song_id, {column}, value, created_at, fit,"
                f" share) SELECT s.id, x.{what} x JOIN kept_songs s ON s.track_id = x.track_id"
                f" WHERE x.source = 'user' AND x.track_id IN ({here})"
                + (" AND x.value IS NOT NULL" if column == "field" else "")
            )
        conn.execute(
            "INSERT OR IGNORE INTO kept_comparisons (scale, left_song, right_song, answer, again,"
            f" created_at) SELECT c.scale, l.id, r.id, c.answer, c.again, c.created_at FROM"
            f" ({compared}) c JOIN kept_songs l ON l.track_id = c.left_id"
            " JOIN kept_songs r ON r.track_id = c.right_id ORDER BY c.id"
        )
        return int(
            conn.execute(f"SELECT COUNT(*) FROM kept_songs WHERE track_id IN ({here})").fetchone()[
                0
            ]
        )


def waiting(conn: sqlite3.Connection) -> int:
    """Songs with answers that aren't in the library."""
    n = conn.execute("SELECT COUNT(*) FROM kept_songs WHERE track_id IS NULL").fetchone()
    return int(n[0])


def summary(conn: sqlite3.Connection) -> dict[str, int]:
    def count(sql: str) -> int:
        return int(conn.execute(f"SELECT COUNT(*) FROM {sql}").fetchone()[0])

    return {
        "songs": count(f"({_ANSWERED})"),
        "comparisons": count("comparisons"),
        "genres": count("genres"),
        "waiting": waiting(conn),
    }


# ------------------------------------------------------------------------ bring back


def _find(conn: sqlite3.Connection, sound: bool) -> dict[int, list[int]]:
    """Waiting song -> its files here, the best match first. Only the same file, the same sound,
    or, for a song whose sound was never read, the same names and length: a wrong match would
    put somebody's answer on another song."""
    rows = conn.execute("SELECT * FROM kept_songs WHERE track_id IS NULL").fetchall()
    found: dict[int, list[int]] = defaultdict(list)
    by_hash: dict[str, list[int]] = defaultdict(list)
    for r in conn.execute(
        "SELECT k.content_hash, t.id FROM (SELECT DISTINCT content_hash FROM kept_songs"
        " WHERE track_id IS NULL AND content_hash IS NOT NULL) k JOIN tracks t"
        " ON t.content_hash = k.content_hash AND t.status = 'present' ORDER BY t.id"
    ):
        by_hash[r[0]].append(r[1])
    for r in rows:
        found[r["id"]] += by_hash.get(r["content_hash"], [])
    if not sound or not rows:
        return found
    library = load_candidates(conn)
    by_name: dict[str, list[Candidate]] = defaultdict(list)
    for c in library:
        if c.match_key:
            by_name[c.match_key].append(c)
    listen = []
    for r in rows:
        if r["fingerprint"]:
            listen.append(_as_candidate(r))
        elif r["match_key"]:
            found[r["id"]] += [
                c.id
                for c in by_name.get(r["match_key"], [])
                if durations_close(c.duration_s, r["duration_s"])
            ]
    wanted = {c.id for c in listen}
    for p in sorted(audio_pairs([*listen, *library], wanted=wanted), key=lambda p: -p.confidence):
        found[-min(p.a, p.b)].append(max(p.a, p.b))
    return {k: list(dict.fromkeys(v)) for k, v in found.items()}


def _as_candidate(r: sqlite3.Row) -> Candidate:
    """A waiting song for the duplicate finder; negative numbers keep it apart from files."""
    c = Candidate(
        id=-r["id"], path="", root_path="", filename="", ext="", size_bytes=None,
        content_hash=None, status="kept", is_lossless=None, bitrate_kbps=None, sample_rate=None,
        duration_s=r["duration_s"], artist=r["artist"], title=r["title"], mix=r["mix"],
        label=None, year=None, has_artwork=None, cutoff_hz=None, quality_verdict=None,
        match_key=r["match_key"],
    )  # fmt: skip
    c.fingerprint = np.frombuffer(r["fingerprint"], dtype="<u4")
    return c


def bring_back(conn: sqlite3.Connection, sound: bool = True) -> dict[str, int]:
    """Give waiting answers back to songs that are here (again). `sound=False` only knows
    unchanged files, which is quick enough for after every scan."""
    out = {"songs": 0, "comparisons": 0}
    if not waiting(conn) and not conn.execute("SELECT 1 FROM kept_songs LIMIT 1").fetchone():
        return out
    found = {k: v for k, v in _find(conn, sound).items() if v}
    touched = sorted({t for v in found.values() for t in v})
    with transaction(conn):
        here = {r[0] for r in conn.execute("SELECT id FROM tracks WHERE status = 'present'")}
        for song, files in found.items():
            files = [t for t in files if t in here]
            if not files:
                continue
            out["songs"] += 1
            for t in files:  # copies of one song: the answer is about all of them
                for sql in (
                    "INSERT OR IGNORE INTO track_genres (track_id, genre_id, source, status,"
                    " created_at, fit, share) SELECT ?, genre_id, 'user', value, created_at, fit,"
                    " share FROM kept_answers WHERE song_id = ? AND genre_id IS NOT NULL",
                    "INSERT OR IGNORE INTO track_labels (track_id, label_id, source, confidence,"
                    " status, created_at) SELECT ?, label_id, 'user', 1, value, created_at"
                    " FROM kept_answers WHERE song_id = ? AND label_id IS NOT NULL",
                    "INSERT OR IGNORE INTO track_values (track_id, field, value, source,"
                    " confidence, status, fetched_at, decided_at) SELECT ?, field, value, 'user',"
                    " 1, 'accepted', created_at, created_at FROM kept_answers"
                    " WHERE song_id = ? AND field IS NOT NULL",
                ):
                    conn.execute(sql, (t, song))
            conn.execute("UPDATE kept_songs SET track_id = ? WHERE id = ?", (files[0], song))
            conn.execute("DELETE FROM kept_answers WHERE song_id = ?", (song,))
        both = (
            "kept_comparisons c JOIN kept_songs l ON l.id = c.left_song"
            " JOIN kept_songs r ON r.id = c.right_song"
            " WHERE l.track_id IS NOT NULL AND r.track_id IS NOT NULL"
        )
        out["comparisons"] = conn.execute(
            "INSERT INTO comparisons (scale, left_id, right_id, answer, again, created_at)"
            f" SELECT c.scale, l.track_id, r.track_id, c.answer, c.again, c.created_at FROM {both}"
            " AND l.track_id != r.track_id AND NOT EXISTS (SELECT 1 FROM comparisons x"
            " WHERE x.scale = c.scale AND x.left_id = l.track_id AND x.right_id = r.track_id"
            " AND x.created_at = c.created_at) ORDER BY c.created_at, c.id"
        ).rowcount
        conn.execute(f"DELETE FROM kept_comparisons WHERE id IN (SELECT c.id FROM {both})")
        # A song that is here and has nothing left to hand over was only a note.
        conn.execute(
            "DELETE FROM kept_songs WHERE track_id IS NOT NULL"
            " AND id NOT IN (SELECT song_id FROM kept_answers)"
            " AND id NOT IN (SELECT left_song FROM kept_comparisons)"
            " AND id NOT IN (SELECT right_song FROM kept_comparisons)"
            " AND id NOT IN (SELECT song_id FROM yardstick)"
        )
        if touched:
            values.refresh_shown(conn, touched)
            labels.refresh(conn, touched)
            genres.recompute(conn, touched)
    if out["comparisons"]:
        ear.update(conn)
    return out


# ------------------------------------------------------------------------ the file


def export(conn: sqlite3.Connection) -> dict[str, Any]:
    """Everything as plain data. The waiting tables are filled with all answers for a moment
    and put back, so the file can't miss anything that would survive a forgotten folder."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        put_aside(conn)
        return _export(conn)
    finally:
        conn.execute("ROLLBACK")


def _export(conn: sqlite3.Connection) -> dict[str, Any]:
    names = {r[0]: r[1] for r in conn.execute("SELECT id, name FROM genres")}
    parents, aliases = defaultdict(list), defaultdict(list)
    for r in conn.execute("SELECT child_id, parent_id FROM genre_parents ORDER BY 1, 2"):
        parents[r[0]].append(names[r[1]])
    for r in conn.execute("SELECT genre_id, alias FROM genre_aliases ORDER BY id"):
        aliases[r[0]].append(r[1])
    label = {
        r[0]: [r[1], r[2]]
        for r in conn.execute(
            "SELECT l.id, s.key, l.name FROM labels l JOIN label_sets s ON s.id = l.set_id"
            " ORDER BY s.id, l.sort"
        )
    }
    said: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in conn.execute("SELECT * FROM kept_answers ORDER BY id"):
        a: dict[str, Any] = {"at": r["created_at"]}
        if r["genre_id"] is not None:
            a |= {"genre": names[r["genre_id"]], "yes": r["value"] == "accepted"}
            if r["fit"]:
                a["fit"] = r["fit"]
            if r["share"]:
                a["share"] = r["share"]
        elif r["label_id"] is not None:
            a |= {"label": label[r["label_id"]], "yes": r["value"] == "accepted"}
        else:
            a |= {"field": r["field"], "value": r["value"]}
        said[r["song_id"]].append(a)
    measured = conn.execute(
        "SELECT * FROM yardstick WHERE said_at IS NOT NULL ORDER BY place"
    ).fetchall()
    used = {r["song_id"] for r in measured} | set(said)
    for r in conn.execute("SELECT left_song, right_song FROM kept_comparisons"):
        used |= set(r)
    songs: list[dict[str, Any]] = []
    number: dict[int, int] = {}
    for r in conn.execute("SELECT * FROM kept_songs ORDER BY id"):
        if r["id"] not in used:
            continue
        number[r["id"]] = len(songs)
        songs.append(
            {
                "artist": r["artist"], "title": r["title"], "mix": r["mix"], "isrc": r["isrc"],
                "seconds": r["duration_s"], "names": r["match_key"], "hash": r["content_hash"],
                "sound": base64.b64encode(r["fingerprint"]).decode() if r["fingerprint"] else None,
                "answers": said[r["id"]],
            }
        )  # fmt: skip
    return {
        "format": FORMAT,
        "version": VERSION,
        "made_at": utc_now(),
        "genres": [
            {
                "name": r["name"], "parents": sorted(parents[r["id"]]), "aliases": aliases[r["id"]],
                "description": r["description"], "own": r["created_by"] == USER,
                "bag": bool(r["bag"]),
                "bpm": None if r["bpm_hint_min"] is None or r["bpm_hint_max"] is None
                else [r["bpm_hint_min"], r["bpm_hint_max"]],
            }
            for r in conn.execute("SELECT * FROM genres ORDER BY id")
        ],
        "links": [
            {
                "from": names[r["from_id"]], "to": names[r["to_id"]], "kind": r["kind"],
                "note": r["note"], "at": r["created_at"],
            }
            for r in conn.execute("SELECT * FROM genre_links ORDER BY from_id, to_id, kind")
        ],
        "addresses": [
            {
                "genre": names[r["genre_id"]], "kind": r["kind"], "at": r["created_at"],
                "names": [n for n in (r["first"], r["second"]) if n],
            }
            for r in conn.execute("SELECT * FROM genre_addresses ORDER BY genre_id")
        ],
        "names": [
            {
                "source": r["source"], "name": r["raw_example"],
                "genre": names.get(r["target_id"]), "own": r["created_by"] == USER,
            }
            for r in conn.execute(
                "SELECT * FROM genre_map WHERE target_kind IN ('genre', 'ignore') ORDER BY id"
            )
        ],
        "labels": list(label.values()),
        "questions": [
            dict(r) for r in conn.execute("SELECT key, name, low, high FROM ear_scales")
        ],
        "songs": songs,
        "comparisons": [
            {
                "question": r["scale"], "left": number[r["left_song"]],
                "right": number[r["right_song"]], "answer": r["answer"],
                "again": bool(r["again"]), "at": r["created_at"],
            }
            for r in conn.execute("SELECT * FROM kept_comparisons ORDER BY created_at, id")
        ],
        "yardstick": [
            {
                "song": number[r["song_id"]], "why": r["why"], "sure": r["sure"],
                "genre": r["genre"], "second": r["second"], "at": r["said_at"],
            }
            for r in measured
        ],
    }  # fmt: skip


Text = Annotated[str, Field(max_length=2000)]
Name = Annotated[str, Field(min_length=1, max_length=200)]


class _Genre(BaseModel):
    name: Name
    parents: list[Name] = []
    aliases: list[Name] = []
    description: Text | None = None
    bpm: tuple[float, float] | None = None
    own: bool = True
    bag: bool = False


class _Link(BaseModel):
    from_: Name = Field(alias="from")
    to: Name
    kind: Literal["influenced", "confused"]
    note: Text | None = None
    at: Name


class _Address(BaseModel):
    genre: Name
    kind: Literal["same", "kind_of", "mix", "mine"]
    names: list[Name] = []
    at: Name

    @model_validator(mode="after")
    def _fits(self) -> _Address:
        if len(self.names) != {"mine": 0, "mix": 2}.get(self.kind, 1):
            raise ValueError("an address with too many or too few names")
        return self


class _Meaning(BaseModel):
    source: Name
    name: Name
    genre: Name | None
    own: bool = True


class _Answer(BaseModel):
    at: Name
    genre: Name | None = None
    label: tuple[Name, Name] | None = None
    field: Name | None = None
    yes: bool = True
    fit: Literal["core", "borderline", "near"] | None = None
    share: float | None = Field(default=None, gt=0, lt=1)
    value: Text = ""


class _Song(BaseModel):
    artist: Text | None = None
    title: Text | None = None
    mix: Text | None = None
    isrc: Text | None = None
    seconds: float | None = None
    names: Text | None = None
    hash: Text | None = None
    sound: str | None = None
    answers: list[_Answer] = []


class _Question(BaseModel):
    key: Name
    name: Name
    low: Text = ""
    high: Text = ""


class _Compared(BaseModel):
    question: Name
    left: int = Field(ge=0)
    right: int = Field(ge=0)
    answer: Literal["left", "right", "same"]
    again: bool = False
    at: Name


class _Measured(BaseModel):
    song: int = Field(ge=0)
    why: Literal["random", "rare", "again"]
    sure: Literal["clear", "borderline", "unknown"]
    genre: Name | None = None
    second: Name | None = None
    at: Name


class _File(BaseModel):
    genres: list[_Genre]
    links: list[_Link] = []
    addresses: list[_Address] = []
    names: list[_Meaning] = []
    labels: list[tuple[Name, Name]] = []
    questions: list[_Question] = []
    songs: list[_Song]
    comparisons: list[_Compared] = []
    yardstick: list[_Measured] = []


def parse(raw: bytes) -> _File:
    """Read and check a file before anything is changed."""
    try:
        doc = json.loads(raw)
    except (ValueError, RecursionError) as e:
        raise AnswersError("This is not a file with Cratewise answers.") from e
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        raise AnswersError("This is not a file with Cratewise answers.")
    if doc.get("version") != VERSION:
        raise AnswersError("This file was made by a newer Cratewise. Update this one first.")
    try:
        file = _File.model_validate(doc)
    except ValidationError as e:
        where = ".".join(str(x) for x in e.errors()[0]["loc"])
        raise AnswersError(f"The file is damaged (at {where}). Nothing was changed.") from e
    known = {genres.normalize(g.name) for g in file.genres}
    above = {
        genres.normalize(g.name): {genres.normalize(p) for p in g.parents} for g in file.genres
    }
    if len(known) != len(file.genres) or any(ps - known for ps in above.values()):
        raise AnswersError("The genre tree in the file is damaged. Nothing was changed.")
    # Take away genres without parents until none is left; what stays goes in a circle.
    while free := {g for g, ps in above.items() if not ps}:
        above = {g: ps - free for g, ps in above.items() if g not in free}
    if above:
        raise AnswersError("The genre tree in the file goes in a circle. Nothing was changed.")
    about = [i for c in file.comparisons for i in (c.left, c.right)]
    if any(i >= len(file.songs) for i in [*about, *(m.song for m in file.yardstick)]):
        raise AnswersError("An answer in the file is about no song. Nothing was changed.")
    return file


def _untouched(conn: sqlite3.Connection) -> bool:
    """Nobody has worked with the genres here yet, so the file's tree can take their place."""
    for sql in (
        "SELECT 1 FROM track_genres WHERE source = 'user'",
        "SELECT 1 FROM kept_answers WHERE genre_id IS NOT NULL",
        "SELECT 1 FROM genres WHERE created_by = 'user'",
        "SELECT 1 FROM genre_map WHERE created_by = 'user'",
    ):
        if conn.execute(sql + " LIMIT 1").fetchone():
            return False
    now = {
        (r[0], r[1])
        for r in conn.execute(
            "SELECT c.name, p.name FROM genre_parents x JOIN genres c ON c.id = x.child_id"
            " JOIN genres p ON p.id = x.parent_id"
        )
    }
    names = {r[0] for r in conn.execute("SELECT name FROM genres")}
    return names == {s.name for s in TREE} and now == {(s.name, p) for s in TREE for p in s.parents}


def _load_tree(conn: sqlite3.Connection, file: _File) -> str:
    """The file's tree instead of the one nobody touched; otherwise only what is missing."""
    norm, now = genres.normalize, utc_now()
    replace = _untouched(conn)
    if replace:
        for table in ("genre_aliases", "genre_parents", "genre_map"):
            conn.execute(f"DELETE FROM {table}")
        keep = {norm(g.name) for g in file.genres}
        for gid, name in conn.execute("SELECT id, name_norm FROM genres").fetchall():
            if name not in keep:
                conn.execute("DELETE FROM genres WHERE id = ?", (gid,))
    known = genres.load_tree(conn).by_norm
    new = [g for g in file.genres if replace or norm(g.name) not in known]
    for g in new:
        low, high = g.bpm or (None, None)
        conn.execute(
            "INSERT INTO genres (name, name_norm, description, bpm_hint_min, bpm_hint_max,"
            " created_by, created_at, bag) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (name_norm)"
            " DO UPDATE SET name = excluded.name, description = excluded.description,"
            " bpm_hint_min = excluded.bpm_hint_min, bpm_hint_max = excluded.bpm_hint_max,"
            " bag = excluded.bag",
            (g.name, norm(g.name), g.description, low, high, USER if g.own else "seed", now,
             g.bag),
        )  # fmt: skip
    known = genres.load_tree(conn).by_norm
    for g in new:
        gid = known[norm(g.name)]
        conn.executemany(
            "INSERT OR IGNORE INTO genre_parents (child_id, parent_id) VALUES (?, ?)",
            [(gid, known[norm(p)]) for p in g.parents if known[norm(p)] != gid],
        )
        conn.executemany(
            "INSERT OR IGNORE INTO genre_aliases (genre_id, alias, alias_norm) VALUES (?, ?, ?)",
            [(gid, a, norm(a)) for a in g.aliases if known.get(norm(a), gid) == gid],
        )
    known = genres.load_tree(conn).by_norm
    had = {(r[0], r[1]) for r in conn.execute("SELECT source, raw_norm FROM genre_map")}
    for m in file.names:
        target = known.get(norm(m.genre)) if m.genre else None
        if (m.source, norm(m.name)) in had or (m.genre and target is None):
            continue  # what a name means here already stays
        conn.execute(
            "INSERT OR IGNORE INTO genre_map (source, raw_norm, raw_example, target_kind,"
            " target_id, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (m.source, norm(m.name), m.name, "genre" if target else "ignore", target,
             USER if m.own else "seed", now),
        )  # fmt: skip
    for x in file.links:
        a, b = known.get(norm(x.from_)), known.get(norm(x.to))
        if a and b and a != b:
            genres.keep_link(conn, a, b, x.kind, x.note, x.at)
    has = {r[0] for r in conn.execute("SELECT genre_id FROM genre_addresses")}
    for d in file.addresses:
        if (at := known.get(norm(d.genre))) and at not in has:  # what I said here stays
            genre_address.keep(conn, at, d.kind, d.names, d.at)
    genres.rebuild_closure(conn)
    return "taken" if replace else "added"


def _labels(conn: sqlite3.Connection, file: _File) -> dict[tuple[str, str], int]:
    def read() -> dict[tuple[str, str], int]:
        return {
            (r[0], genres.normalize(r[1])): r[2]
            for r in conn.execute(
                "SELECT s.key, l.name, l.id FROM labels l JOIN label_sets s ON s.id = l.set_id"
            )
        }

    have = read()
    for kind, name in file.labels:
        if (kind, genres.normalize(name)) not in have:
            try:
                labels.add(conn, kind, name)
            except (labels.LabelError, LookupError):
                continue
    return read()


def _questions(conn: sqlite3.Connection, file: _File) -> dict[str, str]:
    """Key in the file -> key here. Own questions are the same when they have the same name."""
    out = {key: key for key in ear.SCALES}
    here = {fold(s.name): s.key for s in ear.scales(conn)}
    for q in file.questions:
        if q.key in ear.SCALES:
            continue
        try:
            out[q.key] = here.get(fold(q.name)) or ear.add(conn, q.name, q.low, q.high)
        except ear.EarError as e:
            raise AnswersError(f"{e} Nothing was changed.") from e
    return out


def _sound(text: str | None) -> bytes | None:
    if not text:
        return None
    try:
        raw = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        return None
    return raw if raw and len(raw) % 4 == 0 else None


def load(
    conn: sqlite3.Connection, raw: bytes, phase: Callable[[str], None] | None = None
) -> dict[str, Any]:
    """Take in a file: all or nothing. Songs that aren't here wait for the day they are.
    Loading the same file again changes nothing."""
    file = parse(raw)
    if phase:
        phase("Taking in the answers")
    with transaction(conn):
        genres.ensure_seeded(conn)
        labels.ensure_seeded(conn)
        tree = _load_tree(conn, file)
        genre = genres.load_tree(conn).by_norm
        label = _labels(conn, file)
        question = _questions(conn, file)
        old = {
            r[0]: r[1]
            for r in conn.execute(
                "SELECT content_hash, id FROM kept_songs"
                " WHERE track_id IS NULL AND content_hash IS NOT NULL"
            )
        }
        # A yardstick begun here stays; two of them would not be one draw any more.
        here = conn.execute("SELECT 1 FROM yardstick LIMIT 1").fetchone()
        measured = [] if here else file.yardstick
        asked = {i for c in file.comparisons for i in (c.left, c.right)}
        asked |= {m.song for m in measured}
        ids: dict[int, int] = {}
        for i, s in enumerate(file.songs):
            if not s.answers and i not in asked:
                continue
            if s.hash and s.hash in old:
                ids[i] = old[s.hash]
            else:
                cur = conn.execute(
                    "INSERT INTO kept_songs (artist, title, mix, match_key, isrc, duration_s,"
                    " content_hash, fingerprint) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (s.artist, s.title, s.mix, s.names, s.isrc, s.seconds, s.hash, _sound(s.sound)),
                )
                ids[i] = int(cur.lastrowid or 0)
            _keep_answers(conn, ids[i], s.answers, genre, label)
        for c in file.comparisons:
            if c.question in question:
                conn.execute(
                    "INSERT OR IGNORE INTO kept_comparisons (scale, left_song, right_song, answer,"
                    " again, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (question[c.question], ids[c.left], ids[c.right], c.answer, c.again, c.at),
                )
        for place, m in enumerate(measured):
            conn.execute(
                "INSERT INTO yardstick (song_id, place, why, said_at, sure, genre_id, genre,"
                " second_id, second) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (ids[m.song], place, m.why, m.at, m.sure,
                 genre.get(genres.normalize(m.genre or "")), m.genre,
                 genre.get(genres.normalize(m.second or "")), m.second),
            )  # fmt: skip
        genres.recompute(conn)
        if phase:
            phase("Finding the songs by their sound")
        back = bring_back(conn)
    return {"tree": tree, "songs": len(ids), "found": back["songs"], "waiting": waiting(conn),
            "comparisons": back["comparisons"]}  # fmt: skip


def _keep_answers(
    conn: sqlite3.Connection,
    song: int,
    answers: Iterable[_Answer],
    genre: dict[str, int],
    label: dict[tuple[str, str], int],
) -> None:
    for a in answers:
        verdict = "accepted" if a.yes else "rejected"
        column: str
        what: int | str | None
        if a.genre:
            column, what, value = "genre_id", genre.get(genres.normalize(a.genre)), verdict
        elif a.label:
            kind, name = a.label
            column, what, value = "label_id", label.get((kind, genres.normalize(name))), verdict
        elif a.field in values.FIELDS:
            try:
                column, what, value = "field", a.field, values.clean(a.field, a.value)
            except ValueError:
                continue
        else:
            continue
        if what is not None:
            conn.execute(
                f"INSERT OR IGNORE INTO kept_answers (song_id, {column}, value, created_at, fit,"
                " share) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    song,
                    what,
                    value,
                    a.at,
                    a.fit if a.genre and genres.FITS.get(a.fit or "") == verdict else None,
                    a.share if a.genre and a.yes else None,
                ),
            )
