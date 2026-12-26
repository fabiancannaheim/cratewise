"""Identify files online (M12, PLAN_ENRICH.md sections 5 and 6, D-038).

For each file (copies with the same fingerprint share one lookup):
1. ISRC tag → MusicBrainz `isrc/` lookup (cheap, needs no AcoustID);
2. otherwise the fingerprint → AcoustID → candidate recordings with a score;
3. the rules of section 6.2 decide: accept, ask the user, or reject. A different
   production (another remix, a dub, a live version) is never accepted;
4. accepted: the MusicBrainz recording and its best release give artist, title, mix,
   album, label, catalogue no., original year and ISRCs as found values
   (`track_values`, source 'musicbrainz', status 'auto': they fill empty or junk tags and
   never replace a real tag or the user's own value);
5. a cover from the Cover Art Archive when the file has none.

The user's yes / no is final: a file decided by the user is never looked up again
unless asked for explicitly.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from cratewise.analyzers.titles import split_mix
from cratewise.config import Config, OnlineConfig
from cratewise.core import keystore, online, values
from cratewise.core.fpcompress import compress
from cratewise.core.matching import artist_names, fold, normalize_title
from cratewise.core.playlist_match import _title_close, version_of
from cratewise.db import transaction, utc_now

SOURCE = "musicbrainz"
COVER_DIR = "online-covers"

# Section 6.2 (calibrated on the test copy in M12).
AUTO_SCORE = 0.90
ASK_SCORE = 0.70
AUTO_DIFF_S = 3.0
ASK_DIFF_S = 30.0
OTHER_SECONDARY = {"compilation", "dj-mix", "live", "remix", "mixtape/street"}

MB_INC_RECORDING = "artist-credits+isrcs+releases+release-groups+media"


# ---------------------------------------------------------------------- candidates


@dataclass
class Candidate:
    mbid: str
    title: str = ""
    artist: str = ""
    duration_s: float | None = None
    score: float = 0.0
    via: str = "acoustid"
    # filled by `judge`
    diff_s: float | None = None
    names_agree: bool = False
    conflict: str = ""
    verdict: str = ""  # 'pass' | 'reject'
    why: str = ""

    def production(self) -> tuple[str, str]:
        title, mix = split_mix(self.title)
        return normalize_title(title), version_of(mix)


def _credit(ac: Any) -> str:
    if not isinstance(ac, list):
        return ""
    return "".join(f"{a.get('name') or (a.get('artist') or {}).get('name', '')}"
                   f"{a.get('joinphrase', '')}" for a in ac).strip()  # fmt: skip


def parse_acoustid(data: Any) -> list[Candidate]:
    """Candidates from an AcoustID lookup (meta=recordings), best first, one per MBID."""
    best: dict[str, Candidate] = {}
    for res in (data or {}).get("results") or []:
        score = float(res.get("score") or 0)
        for rec in res.get("recordings") or []:
            mbid = rec.get("id")
            if not mbid:
                continue
            artists = rec.get("artists") or []
            artist = "".join(f"{a.get('name', '')}{a.get('joinphrase', '')}" for a in artists)
            if not rec.get("title") and mbid in best:
                continue
            c = Candidate(
                mbid=mbid, title=rec.get("title") or "", artist=artist.strip(),
                duration_s=float(rec["duration"]) if rec.get("duration") else None,
                score=score,
            )  # fmt: skip
            old = best.get(mbid)
            if old is None or c.score > old.score or (not old.title and c.title):
                best[mbid] = c
    return sorted(best.values(), key=lambda c: -c.score)


def parse_isrc(data: Any) -> list[Candidate]:
    recs = (data or {}).get("recordings") or []
    score = 1.0 if len(recs) == 1 else 0.9  # one ISRC, several recordings: less sure
    return [
        Candidate(
            mbid=r["id"],
            title=r.get("title") or "",
            artist=_credit(r.get("artist-credit")),
            duration_s=r["length"] / 1000 if r.get("length") else None,
            score=score,
            via="isrc",
        )
        for r in recs
        if r.get("id")
    ]


# ---------------------------------------------------------------------- the rules (6.2)


@dataclass
class FileFacts:
    """What the file says about itself (the shown values)."""

    track_id: int
    artist: str | None
    title: str | None
    mix: str | None
    album: str | None
    label: str | None
    catalog_no: str | None
    duration_s: float | None
    filename: str = ""

    @property
    def usable_names(self) -> bool:
        return not values.is_junk("artist", self.artist) and not values.is_junk("title", self.title)

    def production(self) -> tuple[str, str]:
        title, mix = self.title or "", self.mix
        if not mix:
            title, mix = split_mix(title)
        return normalize_title(title), version_of(mix)


def judge(f: FileFacts, c: Candidate) -> Candidate:
    """Fill a candidate's signals and pass / reject (section 6.1)."""
    c.diff_s = (
        abs(f.duration_s - c.duration_s)
        if f.duration_s is not None and c.duration_s is not None
        else None
    )
    f_title, f_version = f.production()
    c_title, c_version = c.production()
    title_ok = bool(f_title and c_title) and (f_title == c_title or _title_close(f_title, c_title))
    f_artists = artist_names(f.artist or "")[1]
    c_artists = artist_names(c.artist or "")[1]
    c.names_agree = title_ok and bool(f_artists & c_artists)
    if f.usable_names and f_version != c_version and (title_ok or not c_title):
        c.conflict = (
            f"another version ({c_version or 'original'} instead of {f_version or 'original'})"
        )
    long = (
        c.diff_s is not None
        and c.diff_s > ASK_DIFF_S
        and c.diff_s > 0.1 * max(f.duration_s or 0, c.duration_s or 0)
    )
    if c.score < ASK_SCORE:
        c.verdict, c.why = "reject", f"score {c.score:.2f} is too low"
    elif c.conflict:
        c.verdict, c.why = "reject", c.conflict
    elif long:
        c.verdict, c.why = "reject", f"length differs by {c.diff_s:.0f} s"
    else:
        c.verdict = "pass"
    return c


@dataclass
class Outcome:
    state: str  # 'auto' | 'review' | 'rejected' | 'none'
    best: Candidate | None
    reason: str
    candidates: list[Candidate] = field(default_factory=list)


def decide(f: FileFacts, cands: list[Candidate]) -> Outcome:
    if not cands:
        return Outcome("none", None, "No match found.")
    judged = [judge(f, Candidate(**{k: v for k, v in asdict(c).items()})) for c in cands]
    passing = [c for c in judged if c.verdict == "pass"]
    if not passing:
        top = max(judged, key=lambda c: c.score)
        state = "none" if top.score < ASK_SCORE else "rejected"
        return Outcome(state, top, f"Best match rejected: {top.why}.", judged)
    # Prefer a candidate whose names agree, then the score.
    best = max(passing, key=lambda c: (c.names_agree, c.score))
    productions = {c.production() for c in passing if c.title}
    small_diff = best.diff_s is None or best.diff_s <= AUTO_DIFF_S
    names_ok = best.names_agree or not f.usable_names
    if best.score >= AUTO_SCORE and small_diff and names_ok and len(productions) <= 1:
        return Outcome("auto", best, "Clear match.", judged)
    if len(productions) > 1:
        why = "Several different versions match."
    elif not names_ok:
        why = "Artist or title differ from the file's tags."
    elif not small_diff:
        why = f"The length differs by {best.diff_s:.0f} s (another edit?)."
    else:
        why = f"The match is not certain (score {best.score:.2f})."
    return Outcome("review", best, why, judged)


# ---------------------------------------------------------------------- release choice (6.3)


def choose_release(rec: dict[str, Any], f: FileFacts) -> dict[str, Any] | None:
    releases = rec.get("releases") or []
    if not releases:
        return None
    store = "beatport" in (f.filename or "").casefold()

    def rank(r: dict[str, Any]) -> tuple[Any, ...]:
        rg = r.get("release-group") or {}
        primary = (rg.get("primary-type") or "").casefold()
        secondary = {s.casefold() for s in rg.get("secondary-types") or []}
        matches_file = bool(f.album) and fold(r.get("title") or "") == fold(f.album or "")
        various = fold(_credit(r.get("artist-credit"))) == "various artists"
        digital = any(
            (m.get("format") or "").casefold() == "digital media" for m in r.get("media") or []
        )
        date = r.get("date") or "9999"
        return (
            not matches_file,
            (r.get("status") or "").casefold() != "official",
            primary not in ("single", "ep"),
            bool(secondary & OTHER_SECONDARY),
            various,
            store and not digital,
            date,
        )

    chosen: dict[str, Any] = min(releases, key=rank)
    return chosen


def values_of(
    rec: dict[str, Any], rel: dict[str, Any] | None, rel_full: dict[str, Any] | None
) -> dict[str, list[str]]:
    """Field → found values from a recording and its chosen release."""
    out: dict[str, list[str]] = defaultdict(list)
    title, mix = split_mix(rec.get("title") or "")
    artist = _credit(rec.get("artist-credit"))
    if artist:
        out["artist"].append(artist)
    if title:
        out["title"].append(title)
    if mix:
        out["mix"].append(mix)
    year = (rec.get("first-release-date") or "")[:4]
    if year.isdigit():
        out["year"].append(year)
    for isrc in rec.get("isrcs") or []:
        out["isrc"].append(str(isrc))
    if rel:
        if rel.get("title"):
            out["album"].append(rel["title"])
        for li in (rel_full or {}).get("label-info") or []:
            name = ((li.get("label") or {}).get("name") or "").strip()
            if name and name.casefold() != "[no label]":
                out["label"].append(name)
                cat = (li.get("catalog-number") or "").strip()
                if cat and cat.casefold() != "[none]":
                    out["catalog_no"].append(cat)
                break
    return out


# ---------------------------------------------------------------------- lookups


def mb_recording(client: online.Client, mbid: str, track_id: int | None) -> dict[str, Any] | None:
    url = f"{online.MUSICBRAINZ_URL}/recording/{mbid}?inc={MB_INC_RECORDING}&fmt=json"
    data = client.cached_json(
        "musicbrainz", "mb_recording", mbid, url, what=f"recording {mbid}", track_id=track_id
    )
    return data if isinstance(data, dict) else None


def mb_release(client: online.Client, mbid: str, track_id: int | None) -> dict[str, Any] | None:
    url = f"{online.MUSICBRAINZ_URL}/release/{mbid}?inc=labels&fmt=json"
    data = client.cached_json(
        "musicbrainz", "mb_release", mbid, url, what=f"release {mbid}", track_id=track_id
    )
    return data if isinstance(data, dict) else None


def mb_isrc(client: online.Client, isrc: str, track_id: int | None) -> list[Candidate]:
    url = f"{online.MUSICBRAINZ_URL}/isrc/{isrc}?inc=artist-credits&fmt=json"
    data = client.cached_json(
        "musicbrainz", "mb_isrc", isrc, url, what=f"isrc {isrc}", track_id=track_id
    )
    return parse_isrc(data)


class KeyMissing(online.OnlineError):
    """The AcoustID key is missing or AcoustID doesn't accept it: stops the whole job."""


def _missing(which: str) -> str:
    return (
        f"The AcoustID {which} is missing. Paste it in Settings → Online services (it's "
        "saved as soon as you leave the field), or switch AcoustID off to look up files "
        "with an ISRC only."
    )


# AcoustID's own error codes: 4 invalid API key, 6 invalid user key, 21 user key
# required (from 1 January 2027).
_ACOUSTID_BAD_KEY = {4: "application key", 6: "user key", 21: "user key"}
# Any track id in the right shape: a lookup by track id is the cheapest request that
# makes AcoustID check the key.
_PROBE_TRACK = "9ff43b6a-4f16-427c-93c2-92307ca505e0"


def check_ready(oc: OnlineConfig) -> None:
    """Before a run: everything needed is switched on and the key is there."""
    if not online.enabled(oc, "musicbrainz"):
        raise online.ServiceOff(
            "Switch on MusicBrainz in Settings → Online services to identify tracks."
        )
    if online.enabled(oc, "acoustid"):
        _keys()


def _keys() -> tuple[str, str]:
    """(application key, user key); KeyMissing names the one that's missing."""
    app = keystore.get_key("acoustid_client")
    if not app:
        raise KeyMissing(_missing("application key"))
    user = keystore.get_key("acoustid_user")
    if not user:
        raise KeyMissing(_missing("user key"))
    return app, user


def _bad_key(e: online.OnlineError) -> KeyMissing | None:
    """A key problem hidden in an AcoustID error, or None."""
    code, text = e.code, str(e).casefold()
    which = _ACOUSTID_BAD_KEY.get(code or 0)
    if which is None and ("api key" in text or "user key" in text):
        which = "user key" if "user" in text else "application key"
    if which is None and e.status not in (401, 403):
        return None
    return KeyMissing(
        f"AcoustID doesn't accept the {which or 'key'}. Check it in Settings → Online "
        "services (copy it again from acoustid.org, without spaces).",
        e.status,
    )


def _error_in_answer(status: int, data: Any) -> None:
    """AcoustID can also say "error" in a normal answer: raise it like an HTTP error."""
    if isinstance(data, dict) and data.get("status") == "error":
        err = data.get("error")
        err = err if isinstance(err, dict) else {}
        code = err.get("code") if isinstance(err.get("code"), int) else None
        e = online.OnlineError(f"AcoustID error: {err.get('message') or 'no details'}",
                               status, code)  # fmt: skip
        raise _bad_key(e) or e


def check_acoustid_key(client: online.Client) -> None:
    """Ask AcoustID whether it accepts the application key (one small request).
    Raises KeyMissing when it's missing or refused, OnlineError when AcoustID can't be
    reached."""
    app, user = _keys()
    try:
        status, data = client.request(
            "acoustid", f"{online.ACOUSTID_URL}/lookup",
            form={"client": app, "user": user, "trackid": _PROBE_TRACK},
            headers={"Acoustid-User-Key": user}, what="key check",
        )  # fmt: skip
    except online.OnlineError as e:
        raise (_bad_key(e) or e) from None
    _error_in_answer(status, data)


def acoustid_lookup(
    client: online.Client, fp: str, duration: int, track_id: int | None
) -> list[Candidate]:
    key = f"{hashlib.sha1(fp.encode('ascii')).hexdigest()}:{duration}"
    hit = online.cache_get(client.conn, "acoustid", key)
    if hit is not None:
        return parse_acoustid(hit[1])
    app, user = _keys()
    form = {"client": app, "user": user, "duration": str(duration), "fingerprint": fp,
            "meta": "recordings"}  # fmt: skip
    try:
        status, data = client.request(
            "acoustid", f"{online.ACOUSTID_URL}/lookup", form=form,
            headers={"Acoustid-User-Key": user}, what="fingerprint lookup", track_id=track_id,
        )  # fmt: skip
    except online.OnlineError as e:
        raise (_bad_key(e) or e) from None
    _error_in_answer(status, data)
    if status == 404 or not isinstance(data, dict) or data.get("status") != "ok":
        data = {"status": "ok", "results": []}
    online.cache_put(client.conn, "acoustid", key, 200, data)
    return parse_acoustid(data)


def fetch_cover(
    client: online.Client, data_dir: Path, release: dict[str, Any], track_id: int
) -> str:
    """File name of the front cover in <data>/online-covers, or '' if there is none."""
    folder = data_dir / COVER_DIR
    rid = release.get("id")
    rgid = (release.get("release-group") or {}).get("id")
    for kind, mbid in (("release", rid), ("release-group", rgid)):
        if not mbid:
            continue
        name = f"{kind}-{mbid}.jpg"
        if (folder / name).is_file():
            return name
        hit = online.cache_get(client.conn, "caa", f"{kind}/{mbid}")
        if hit is not None and hit[0] == 404:
            continue
        url = f"{online.COVERART_URL}/{kind}/{mbid}/front-500"
        status, body = client.request(
            "coverart", url, what=f"cover {kind} {mbid}", track_id=track_id, raw=True
        )
        if status == 404 or not body:
            online.cache_put(client.conn, "caa", f"{kind}/{mbid}", 404, None)
            continue
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder / f"{name}.tmp"
        tmp.write_bytes(body)
        tmp.replace(folder / name)
        return name
    return ""


# ---------------------------------------------------------------------- storing results


def _facts(conn: sqlite3.Connection, track_ids: list[int]) -> dict[int, FileFacts]:
    marks = ",".join("?" * len(track_ids))
    rows = conn.execute(
        f"SELECT id, artist, title, mix, album, label, catalog_no, duration_s, filename"
        f" FROM tracks WHERE id IN ({marks})",
        track_ids,
    ).fetchall()
    return {
        r["id"]: FileFacts(
            r["id"],
            r["artist"],
            r["title"],
            r["mix"],
            r["album"],
            r["label"],
            r["catalog_no"],
            r["duration_s"],
            r["filename"] or "",
        )
        for r in rows
    }


def _cand_json(cands: list[Candidate]) -> str:
    keep = ("mbid", "title", "artist", "duration_s", "score", "via", "diff_s", "names_agree",
            "conflict", "verdict", "why")  # fmt: skip
    return json.dumps([{k: getattr(c, k) for k in keep} for c in cands[:8]])


def save_identification(
    conn: sqlite3.Connection,
    track_id: int,
    state: str,
    *,
    best: Candidate | None = None,
    reason: str = "",
    candidates: list[Candidate] | None = None,
    release_mbid: str | None = None,
    cover: str | None = None,
    decided: bool = False,
) -> None:
    conn.execute(
        """INSERT INTO identifications (track_id, state, recording_mbid, release_mbid, cover,
               score, length_diff_s, via, reason, candidates, looked_up_at, decided_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT (track_id) DO UPDATE SET state = excluded.state,
               recording_mbid = excluded.recording_mbid, release_mbid = excluded.release_mbid,
               cover = excluded.cover, score = excluded.score,
               length_diff_s = excluded.length_diff_s, via = excluded.via,
               reason = excluded.reason,
               candidates = coalesce(excluded.candidates, identifications.candidates),
               looked_up_at = excluded.looked_up_at, decided_at = excluded.decided_at""",
        (
            track_id, state, best.mbid if best else None, release_mbid, cover,
            best.score if best else None, best.diff_s if best else None,
            best.via if best else None, reason,
            _cand_json(candidates) if candidates is not None else None,
            utc_now(), utc_now() if decided else None,
        ),
    )  # fmt: skip


def drop_found(conn: sqlite3.Connection, track_id: int) -> None:
    """Remove the values an identification brought (the user's decisions on single
    values, 'accepted' / 'rejected', stay)."""
    conn.execute(
        "DELETE FROM track_values WHERE track_id = ? AND source = ?"
        " AND status IN ('auto', 'review')",
        (track_id, SOURCE),
    )


def write_values(
    conn: sqlite3.Connection,
    track_id: int,
    found: dict[str, list[str]],
    confidence: float,
    recording_mbid: str,
) -> int:
    n = 0
    url = f"https://musicbrainz.org/recording/{recording_mbid}"
    for fname, vals in found.items():
        for v in vals:
            try:
                if values.add_found(
                    conn, track_id, fname, v, SOURCE, "auto", round(confidence, 3),
                    source_ref=recording_mbid, url=url,
                ):  # fmt: skip
                    n += 1
            except values.BadValue:
                continue
    return n


def apply_identity(
    client: online.Client,
    data_dir: Path,
    f: FileFacts,
    cand: Candidate,
    *,
    state: str,
    reason: str,
    candidates: list[Candidate] | None,
    confidence: float,
    decided: bool = False,
    want_cover: bool = False,
) -> int:
    """Look up the recording and release (cached), store the values and the result."""
    rec = mb_recording(client, cand.mbid, f.track_id)
    if rec is None:
        with transaction(client.conn):
            save_identification(
                client.conn, f.track_id, "none", best=cand, candidates=candidates,
                reason="MusicBrainz doesn't know this recording any more.",
            )  # fmt: skip
        return 0
    rel = choose_release(rec, f)
    rel_full = mb_release(client, rel["id"], f.track_id) if rel and rel.get("id") else None
    cover = None
    if want_cover and rel and online.enabled(client.cfg, "coverart"):
        try:
            cover = fetch_cover(client, data_dir, rel_full or rel, f.track_id)
        except online.OnlineError:
            cover = None
    found = values_of(rec, rel, rel_full)
    with transaction(client.conn):
        drop_found(client.conn, f.track_id)
        n = write_values(client.conn, f.track_id, found, confidence, cand.mbid)
        save_identification(
            client.conn, f.track_id, state, best=cand, reason=reason, candidates=candidates,
            release_mbid=rel.get("id") if rel else None, cover=cover, decided=decided,
        )  # fmt: skip
        values.refresh_shown(client.conn, [f.track_id])
    return n


# ---------------------------------------------------------------------- the job


def _todo(conn: sqlite3.Connection, params: dict[str, Any]) -> list[sqlite3.Row]:
    ids = params.get("track_ids")
    again = bool(params.get("again"))
    where = ["t.status = 'present'"]
    args: list[Any] = []
    if ids:
        where.append(f"t.id IN ({','.join('?' * len(ids))})")
        args.extend(int(i) for i in ids)
    if again:  # everything the user didn't decide
        where.append("(i.track_id IS NULL OR i.decided_at IS NULL)")
    else:
        where.append("(i.track_id IS NULL OR i.state = 'failed')")
    return conn.execute(
        f"""SELECT t.id, t.fingerprint, t.duration_s, t.has_artwork,
                   coalesce((SELECT v.value FROM track_values v WHERE v.track_id = t.id
                             AND v.field = 'isrc' AND v.source = 'user'), t.tag_isrc) AS isrc
            FROM tracks t LEFT JOIN identifications i ON i.track_id = t.id
            WHERE {" AND ".join(where)} ORDER BY t.id""",
        args,
    ).fetchall()


def run(
    conn: sqlite3.Connection,
    cfg: Config,
    data_dir: Path,
    params: dict[str, Any],
    *,
    checkpoint: Any = None,
    progress: Any = None,
    error: Any = None,
    client: online.Client | None = None,
) -> dict[str, Any]:
    oc: OnlineConfig = cfg.online
    check_ready(oc)
    client = client or online.Client(conn, oc)
    use_acoustid = online.enabled(oc, "acoustid")
    rows = _todo(conn, params)
    groups: dict[str, list[sqlite3.Row]] = defaultdict(list)
    for r in rows:
        key = hashlib.sha1(r["fingerprint"]).hexdigest() if r["fingerprint"] else f"id{r['id']}"
        groups[key].append(r)
    counts: dict[str, int] = defaultdict(int)
    done = 0
    for members in groups.values():
        if checkpoint:
            checkpoint()
        ids = [r["id"] for r in members]
        facts = _facts(conn, ids)
        first = members[0]
        isrc = next((r["isrc"] for r in members if r["isrc"]), None)
        has_fp = any(r["fingerprint"] and r["duration_s"] for r in members)
        if not isrc and not (use_acoustid and has_fp):
            # Nothing to look up with yet (not analysed, or AcoustID off): left for later.
            counts["skipped"] += len(members)
            done += len(members)
            if progress:
                progress(done, len(rows))
            continue
        try:
            cands: list[Candidate] = []
            if isrc:
                cands = mb_isrc(client, isrc.upper(), first["id"])
            if not any(c.score >= AUTO_SCORE for c in cands) and use_acoustid:
                fp_row = next((r for r in members if r["fingerprint"]), None)
                if fp_row is not None and fp_row["duration_s"]:
                    raw = values_from_blob(fp_row["fingerprint"])
                    more = acoustid_lookup(
                        client, compress(raw), round(fp_row["duration_s"]), fp_row["id"]
                    )
                    seen = {c.mbid for c in cands}
                    cands += [c for c in more if c.mbid not in seen]
            for r in members:
                f = facts[r["id"]]
                out = decide(f, cands)
                if out.state in ("auto", "review") and out.best is not None:
                    conf = (
                        min(out.best.score, 1 - (out.best.diff_s or 0) / ASK_DIFF_S)
                        if out.state == "auto"
                        else out.best.score
                    )
                    if out.state == "auto":
                        apply_identity(
                            client, data_dir, f, out.best, state="auto", reason=out.reason,
                            candidates=out.candidates, confidence=conf,
                            want_cover=not r["has_artwork"],
                        )  # fmt: skip
                    else:
                        # Look the best one up now, so a "yes" later needs no network.
                        mb_recording(client, out.best.mbid, r["id"])
                        with transaction(conn):
                            drop_found(conn, r["id"])
                            save_identification(
                                conn, r["id"], "review", best=out.best, reason=out.reason,
                                candidates=out.candidates,
                            )  # fmt: skip
                            values.refresh_shown(conn, [r["id"]])
                else:
                    with transaction(conn):
                        drop_found(conn, r["id"])
                        save_identification(
                            conn, r["id"], out.state, best=out.best, reason=out.reason,
                            candidates=out.candidates,
                        )  # fmt: skip
                        values.refresh_shown(conn, [r["id"]])
                counts[out.state] += 1
        except (KeyMissing, online.ServiceOff):
            raise
        except online.OnlineError as e:
            if e.status in (401, 403):
                raise
            with transaction(conn):
                for r in members:
                    save_identification(conn, r["id"], "failed", reason=str(e))
            counts["failed"] += len(members)
            if error:
                error(str(e), track_id=first["id"])
        done += len(members)
        if progress:
            progress(done, len(rows))
    return {
        "tracks": len(rows),
        "lookups": len(groups),
        "requests": client.requests,
        **{
            k: counts.get(k, 0) for k in ("auto", "review", "rejected", "none", "failed", "skipped")
        },
    }


def values_from_blob(blob: bytes) -> list[int]:
    from cratewise.analyzers.fingerprint import from_blob

    return [int(v) for v in from_blob(blob)]


# ---------------------------------------------------------------------- the user's say


def accept(client: online.Client, data_dir: Path, track_ids: list[int], mbid: str) -> int:
    """The user says: these files are this recording."""
    conn = client.conn
    n = 0
    for tid in track_ids:
        row = conn.execute(
            "SELECT i.candidates, t.has_artwork FROM tracks t"
            " LEFT JOIN identifications i ON i.track_id = t.id WHERE t.id = ?",
            (tid,),
        ).fetchone()
        if row is None:
            continue
        cands = [Candidate(**c) for c in json.loads(row["candidates"] or "[]")]
        cand = next((c for c in cands if c.mbid == mbid), None) or Candidate(mbid, score=1.0)
        f = _facts(conn, [tid])[tid]
        judge(f, cand)
        apply_identity(
            client, data_dir, f, cand, state="accepted", reason="You confirmed it.",
            candidates=None, confidence=1.0, decided=True,
            want_cover=not row["has_artwork"],
        )  # fmt: skip
        n += 1
    return n


def reject(conn: sqlite3.Connection, track_ids: list[int]) -> int:
    """The user says: not this recording. Its values go; it isn't looked up again."""
    with transaction(conn):
        n = 0
        for tid in track_ids:
            cur = conn.execute(
                "UPDATE identifications SET state = 'rejected', decided_at = ?,"
                " reason = 'You said this is not the right recording.', cover = NULL"
                " WHERE track_id = ?",
                (utc_now(), tid),
            )
            if cur.rowcount:
                drop_found(conn, tid)
                n += 1
        values.refresh_shown(conn, track_ids)
    return n


def forget(conn: sqlite3.Connection, track_ids: list[int]) -> int:
    """Back to "not looked up yet" (for "look up again")."""
    with transaction(conn):
        for tid in track_ids:
            drop_found(conn, tid)
        marks = ",".join("?" * len(track_ids))
        cur = conn.execute(f"DELETE FROM identifications WHERE track_id IN ({marks})", track_ids)
        values.refresh_shown(conn, track_ids)
    return cur.rowcount


# ---------------------------------------------------------------------- reading


def status_counts(conn: sqlite3.Connection) -> dict[str, int]:
    out = {s: 0 for s in ("auto", "accepted", "review", "rejected", "none", "failed")}
    for r in conn.execute(
        "SELECT i.state, COUNT(*) AS n FROM identifications i JOIN tracks t ON t.id = i.track_id"
        " WHERE t.status = 'present' GROUP BY i.state"
    ):
        out[r["state"]] = r["n"]
    total = conn.execute("SELECT COUNT(*) FROM tracks WHERE status = 'present'").fetchone()[0]
    out["not_tried"] = total - sum(out.values())
    out["total"] = total
    return out


def review_count(conn: sqlite3.Connection) -> int:
    return int(
        conn.execute(
            "SELECT COUNT(*) FROM identifications i JOIN tracks t ON t.id = i.track_id"
            " WHERE i.state = 'review' AND t.status = 'present'"
        ).fetchone()[0]
    )


def review_items(conn: sqlite3.Connection, limit: int = 100) -> dict[str, Any]:
    rows = conn.execute(
        """SELECT i.*, t.artist, t.title, t.mix, t.album, t.duration_s, t.filename
           FROM identifications i JOIN tracks t ON t.id = i.track_id
           WHERE i.state = 'review' AND t.status = 'present'
           ORDER BY i.recording_mbid, t.id LIMIT ?""",
        (limit,),
    ).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        d["candidates"] = [c for c in json.loads(r["candidates"] or "[]") if c["verdict"] == "pass"]
        items.append(d)
    return {"items": items, "total": review_count(conn)}


def track_identity(conn: sqlite3.Connection, track_id: int) -> dict[str, Any] | None:
    r = conn.execute("SELECT * FROM identifications WHERE track_id = ?", (track_id,)).fetchone()
    if r is None:
        return None
    d = dict(r)
    d["candidates"] = json.loads(r["candidates"] or "[]")
    rec_row = conn.execute(
        "SELECT body FROM ext_cache WHERE source = 'mb_recording' AND key = ?",
        (r["recording_mbid"] or "",),
    ).fetchone()
    rel_row = conn.execute(
        "SELECT body FROM ext_cache WHERE source = 'mb_release' AND key = ?",
        (r["release_mbid"] or "",),
    ).fetchone()
    d["recording"] = _summary_rec(rec_row)
    d["release"] = _summary_rel(rel_row)
    return d


def _load(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None or row["body"] is None:
        return None
    import zlib

    data = json.loads(zlib.decompress(row["body"]))
    return data if isinstance(data, dict) else None


def _summary_rec(row: sqlite3.Row | None) -> dict[str, Any] | None:
    rec = _load(row)
    if rec is None:
        return None
    return {
        "title": rec.get("title"),
        "artist": _credit(rec.get("artist-credit")),
        "length_s": rec["length"] / 1000 if rec.get("length") else None,
        "first_release": rec.get("first-release-date"),
        "isrcs": rec.get("isrcs") or [],
        "releases": len(rec.get("releases") or []),
    }


def _summary_rel(row: sqlite3.Row | None) -> dict[str, Any] | None:
    rel = _load(row)
    if rel is None:
        return None
    li: dict[str, Any] = next(iter(rel.get("label-info") or []), {}) or {}
    return {
        "title": rel.get("title"),
        "date": rel.get("date"),
        "label": (li.get("label") or {}).get("name"),
        "catalog_no": li.get("catalog-number"),
    }


def cover_file(conn: sqlite3.Connection, data_dir: Path, track_id: int) -> Path | None:
    r = conn.execute(
        "SELECT cover FROM identifications WHERE track_id = ? AND state IN ('auto', 'accepted')",
        (track_id,),
    ).fetchone()
    if r is None or not r["cover"]:
        return None
    p = data_dir / COVER_DIR / r["cover"]
    return p if p.is_file() else None
