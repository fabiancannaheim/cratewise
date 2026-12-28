"""Better copies of songs that are there already (M21, docs/PLAN_UPGRADE.md section 5).

An upgrade is a group of duplicates whose copy to keep is really better than the others. The
duplicate finder says which files belong together; here the copy to keep is compared with each
other copy once more, and more strictly:

- ready: the same recording for sure, and better in every way that was measured
- look:  probably, but something should be heard or decided by the user first
- no:    the new file isn't better (a "lossless" purchase made from an MP3, for example)

Swapping goes through the normal quarantine plan with the group (core/actions.py), so playlists,
cues and the user's own values move to the new file, and one undo takes everything back.
Only reads files' data from the database; moves nothing itself.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from collections.abc import Iterable, Sequence
from typing import Any

from cratewise.core.duplicates import (
    DURATION_TOLERANCE_S,
    FP_THRESHOLD,
    Candidate,
    durations_close,
    fingerprint_similarity,
    load_tracks,
)
from cratewise.core.issues import QUIET_LU
from cratewise.core.playlist_export import (
    bandcamp_search,
    beatport_search,
    search_query,
    song_label,
)
from cratewise.db import transaction, utc_now

READY, LOOK, NO = "ready", "look", "no"
NO_BETTER = "The new file isn't better."
BAD = ("fake_lossless", "low_bitrate")
FAULTS = ("truncated", "dropouts")  # a damaged file
CLUB = ("mono_bass_loss", "clipping")
MORE_HIGHS_HZ = 1000  # the end of the sound is found to a few hundred Hz

COLUMNS = (
    "id", "path", "filename", "ext", "status", "is_lossless", "bitrate_kbps", "bitrate_mode",
    "bit_depth", "duration_s", "artist", "title", "mix", "cutoff_hz", "quality_verdict", "lufs",
    "size_bytes", "isrc", "bpm", "key_camelot",
)  # fmt: skip


def _tracks(conn: sqlite3.Connection, ids: Iterable[int]) -> dict[int, dict[str, Any]]:
    """The songs with the problems found in them (also those the user ignores)."""
    wanted = json.dumps(sorted(set(ids)))
    out = {
        r["id"]: {**dict(r), "problems": []}
        for r in conn.execute(
            f"SELECT {', '.join(COLUMNS)} FROM tracks WHERE id IN (SELECT value FROM json_each(?))",
            (wanted,),
        )
    }
    for tid, kind in conn.execute(
        "SELECT track_id, kind FROM issues WHERE track_id IN (SELECT value FROM json_each(?))"
        " ORDER BY kind",
        (wanted,),
    ):
        if tid in out:
            out[tid]["problems"].append(kind)
    return out


def _numbers(t: dict[str, Any]) -> dict[str, Any]:
    """What is remembered about a file for the before and after."""
    kinds = {*BAD, *FAULTS, *CLUB, "suspicious_lossless", "quiet"}
    return {
        **{k: t[k] for k in ("ext", "is_lossless", "bitrate_kbps", "cutoff_hz", "quality_verdict")},
        "problems": [p for p in t["problems"] if p in kinds],
    }


# ---------------------------------------------------------------------- the two questions


def same_recording(new: Candidate, old: Candidate, isrc: tuple[str | None, str | None]) -> str:
    """Empty if it is for sure, else why it isn't."""
    mixes = [t.match_key.rpartition("|")[2] if t.match_key else None for t in (new, old)]
    if mixes[0] is not None and mixes[1] is not None and mixes[0] != mixes[1]:
        return f"Different version names: {old.mix or 'none'} and {new.mix or 'none'}."
    apart = abs((new.duration_s or 0) - (old.duration_s or 1e9))
    if isrc[0] and isrc[0] == isrc[1] and apart <= DURATION_TOLERANCE_S:
        return ""
    if not durations_close(new.duration_s, old.duration_s):
        return "They aren't equally long."
    if new.content_hash and new.content_hash == old.content_hash:
        return ""
    if new.fingerprint is None or old.fingerprint is None:
        return "Their sound hasn't been compared yet."
    for shifts in (range(-3, 4), range(-40, 41)):  # nearly always the first, and it is quick
        if fingerprint_similarity(new.fingerprint, old.fingerprint, shifts)[0] >= FP_THRESHOLD:
            return ""
    return "Their sound isn't quite the same."


def _lossless(t: dict[str, Any]) -> bool:
    return bool(t["is_lossless"]) and t["quality_verdict"] != "fake_lossless"


def needs_better(t: dict[str, Any]) -> bool:
    return t["quality_verdict"] in BAD or any(p in FAULTS for p in t["problems"])


def judge(new: dict[str, Any], old: dict[str, Any]) -> tuple[str, list[str], list[str]]:
    """(ready | look | no, what is better, what speaks against it)."""
    gains: list[str] = []
    against: list[str] = []
    if new["quality_verdict"] in BAD:
        fake = new["quality_verdict"] == "fake_lossless"
        return NO, [], ["The new file is a fake too: made from an MP3." if fake
                        else "The new file is below club quality too."]  # fmt: skip
    if new["quality_verdict"] is None:
        return LOOK, [], ["The new file isn't analyzed yet."]
    if new["quality_verdict"] == "unknown":  # silent, a low sample rate, or very dark
        return LOOK, [], ["The new file's sound couldn't be measured."]
    if "truncated" in new["problems"] and "truncated" not in old["problems"]:
        return NO, [], ["The new file stops early."]

    if _lossless(new) and not _lossless(old):
        gains.append("really lossless")
    hz = (new["cutoff_hz"] or 0) - (old["cutoff_hz"] or 0)
    if old["cutoff_hz"] and hz >= MORE_HIGHS_HZ:
        gains.append("more highs")
    for kind, text in (("truncated", "plays to the end"), ("dropouts", "no dropouts")):
        if kind in old["problems"] and kind not in new["problems"]:
            gains.append(text)

    if new["quality_verdict"] == "suspicious":
        against.append("The new file may be made from an MP3 itself.")
    if new["cutoff_hz"] and hz <= -MORE_HIGHS_HZ:
        against.append("The new file has fewer highs.")
    if _lossless(old) and not _lossless(new):
        against.append("The old file is lossless, the new one isn't.")
    for kind, text in (
        ("dropouts", "The new file has dropouts."),
        ("mono_bass_loss", "The new file loses its bass in mono."),
        ("clipping", "The new file is clipped heavily."),
    ):
        if kind in new["problems"] and kind not in old["problems"]:
            against.append(text)
    if new["lufs"] is not None and old["lufs"] is not None:
        quieter = old["lufs"] - new["lufs"]
        if quieter >= QUIET_LU:
            against.append(f"The new file is {quieter:.0f} dB quieter.")
    if not gains:
        return NO, [], against or [NO_BETTER]
    return (LOOK if against else READY), gains, against


# ---------------------------------------------------------------------- the lists


def find(conn: sqlite3.Connection, group_ids: Sequence[int] | None = None) -> list[dict[str, Any]]:
    """Open groups with a copy that needed something better (or only an MP3 where the new one is
    lossless), or that the user wants a better copy of. A group is as good as its worst pair."""
    rows = conn.execute(
        """SELECT g.id, g.keeper_track_id AS keeper, g.keeper_source, m.track_id
           FROM duplicate_groups g
           JOIN duplicate_members m ON m.group_id = g.id
           JOIN tracks t ON t.id = m.track_id AND t.status = 'present'
           JOIN tracks k ON k.id = g.keeper_track_id AND k.status = 'present'
           WHERE g.status = 'open' AND g.kind != 'exact'
             AND (? IS NULL OR g.id IN (SELECT value FROM json_each(?)))
           ORDER BY g.id, m.track_id""",
        (None if group_ids is None else 1, json.dumps(list(group_ids or []))),
    ).fetchall()
    groups: dict[int, dict[str, Any]] = {}
    for r in rows:
        g = groups.setdefault(r["id"], {"keeper": r["keeper"], "old": []})
        if r["track_id"] != r["keeper"]:
            g["old"].append(r["track_id"])
    groups = {k: g for k, g in groups.items() if g["old"]}
    tracks = _tracks(conn, [i for g in groups.values() for i in (g["keeper"], *g["old"])])
    marked = {r[0] for r in conn.execute("SELECT track_id FROM wanted_upgrades")}

    out = []
    for gid, g in groups.items():
        new, olds = tracks[g["keeper"]], [tracks[i] for i in g["old"]]
        if new["id"] in marked:  # what came in is worse than the file it should replace
            out.append(_no_help(gid, new, olds))
            continue
        if not any(
            needs_better(o) or o["id"] in marked or (_lossless(new) and not _lossless(o))
            for o in olds
        ):
            continue
        out.append(
            {
                "group_id": gid, "level": NO, "gains": [], "against": [],
                "wanted": any(o["id"] in marked for o in olds), "new": new, "old": olds,
            }
        )  # fmt: skip
    _judge_all(conn, [u for u in out if not u["against"]])
    out = [u for u in out if u["level"] != NO or u["wanted"]]  # the rest is for Duplicates
    order = {READY: 0, LOOK: 1, NO: 2}
    out.sort(key=lambda u: (order[u["level"]], (u["new"]["artist"] or "").casefold(),
                            (u["new"]["title"] or u["new"]["filename"]).casefold()))  # fmt: skip
    return out


def _no_help(gid: int, kept: dict[str, Any], others: list[dict[str, Any]]) -> dict[str, Any]:
    _, _, against = judge(others[0], kept)
    return {
        "group_id": gid, "level": NO, "gains": [], "wanted": True, "new": others[0], "old": [kept],
        "against": against or ["The file you have is still the better one."],
    }  # fmt: skip


def _judge_all(conn: sqlite3.Connection, found: list[dict[str, Any]]) -> None:
    """Every copy against the new file itself. A swap takes all of them away, so one that is
    better, or not the same song, keeps the whole group out."""
    ids = [t["id"] for u in found for t in (u["new"], *u["old"])]
    files = {c.id: c for i in range(0, len(ids), 500) for c in load_tracks(conn, ids[i : i + 500])}
    for u in found:
        new, several = u["new"], len(u["old"]) > 1
        levels: list[str] = []
        gains: list[str] = []
        against: list[str] = []
        stays = False
        for o in u["old"]:
            level, better, worse = judge(new, o)
            why = same_recording(files[new["id"]], files[o["id"]], (new["isrc"], o["isrc"]))
            if level == NO:
                stays = stays or worse != [NO_BETTER] or bool(why)
            elif why:
                level, worse = LOOK, [*worse, why]
            levels.append(level)
            gains += better
            if worse != [NO_BETTER] or not several:
                against += [f"{o['filename']}: {w}" if several else w for w in worse]
        better_ones = [x for x in levels if x != NO]
        if several and stays and better_ones:
            against = ["Another copy of this song is better or different. Decide under Duplicates."]
        elif better_ones:
            u["level"] = LOOK if LOOK in better_ones else READY
        u["gains"] = list(dict.fromkeys(gains)) if u["level"] != NO else []
        u["against"] = list(dict.fromkeys(against)) or ([NO_BETTER] if u["level"] == NO else [])


def pairs(found: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """What a batch writes down about its replacements (actions.record_plan)."""
    return [
        {"old": o["id"], "new": u["new"]["id"], "before": _numbers(o), "after": _numbers(u["new"])}
        for u in found
        for o in u["old"]
    ]


def done(conn: sqlite3.Connection) -> dict[str, Any]:
    """How many files were replaced and what was wrong with them. Undone ones don't count."""
    rows = conn.execute(
        """SELECT u.before FROM upgrades u
           JOIN action_log a ON a.batch_id = u.batch_id AND a.track_id = u.old_track_id
           WHERE a.status = 'applied'"""
    ).fetchall()
    was: Counter[str] = Counter()
    for r in rows:
        was.update(json.loads(r[0])["problems"])
    return {"files": len(rows), "was": dict(was.most_common())}


# ---------------------------------------------------------------------- wanted


def want(conn: sqlite3.Connection, track_ids: Sequence[int], wanted: bool) -> list[int]:
    """Put songs on the list of better copies to get, or take them off. Returns those that changed,
    so an undo touches nothing else."""
    ids = json.dumps(list(track_ids))
    with transaction(conn):
        have = {
            r[0]
            for r in conn.execute(
                "SELECT track_id FROM wanted_upgrades"
                " WHERE track_id IN (SELECT value FROM json_each(?))",
                (ids,),
            )
        }
        if not wanted:
            conn.executemany(
                "DELETE FROM wanted_upgrades WHERE track_id = ?", [(i,) for i in sorted(have)]
            )
            return sorted(have)
        new = [
            r[0]
            for r in conn.execute(
                "SELECT id FROM tracks WHERE id IN (SELECT value FROM json_each(?)) ORDER BY id",
                (ids,),
            )
            if r[0] not in have
        ]
        now = utc_now()
        conn.executemany("INSERT INTO wanted_upgrades VALUES (?, ?)", [(i, now) for i in new])
    return new


def wanted(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """The better copies to get, newest first. A replaced file is gone from the list; an undo
    brings it back. `found`: a copy came in, and how good it is."""
    rows = conn.execute(
        """SELECT t.id, w.added_at FROM wanted_upgrades w
           JOIN tracks t ON t.id = w.track_id AND t.status != 'quarantined'
           ORDER BY w.added_at DESC, t.id DESC"""
    ).fetchall()
    if not rows:
        return []
    tracks = _tracks(conn, [r["id"] for r in rows])
    ids = json.dumps([r["id"] for r in rows])
    groups = [
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT group_id FROM duplicate_members"
            " WHERE track_id IN (SELECT value FROM json_each(?))",
            (ids,),
        )
    ]
    found = {o["id"]: u for u in find(conn, groups) for o in u["old"]}
    out = []
    for r in rows:
        t = tracks[r["id"]]
        title = t["title"] or t["filename"]
        q = search_query([], t["artist"] or "", title, t["mix"])
        u = found.get(t["id"])
        out.append(
            {
                **{k: t[k] for k in ("id", "artist", "mix", "duration_s", "bpm", "key_camelot")},
                "title": title, **_numbers(t), "added_at": r["added_at"],
                "found": u["level"] if u else None,
                "text": song_label(t["artist"] or "", title, t["mix"]),
                "query": q, "beatport": beatport_search(q), "bandcamp": bandcamp_search(q),
            }
        )  # fmt: skip
    return out
