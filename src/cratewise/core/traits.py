"""What can be heard in a song, as its place in the user's own library (D-096): 0 is the least
danceable song of all, 1 the most. The models' own numbers say little here: they learned from all
kinds of music, and in a library of house and techno nearly every song is "0.99 danceable".

Made from stored analysis only (no audio is read), after every analysis, for all songs at once:
one new song moves the place of the others.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from cratewise.db import transaction

if TYPE_CHECKING:  # NumPy takes long to load, and isn't needed to start the program
    import numpy as np
    from numpy.typing import NDArray

    Floats = NDArray[np.float64]


@dataclass(frozen=True)
class Trait:
    key: str
    name: str
    low: str  # the words at both ends
    high: str
    source: str  # a column of `tracks`, "theme:…", "tempo_key:…" or "wave:…"

    @property
    def models(self) -> bool:
        """Needs the optional sound models."""
        return self.source.startswith("theme:") or self.source in _MODEL_COLUMNS


_MODEL_COLUMNS = {
    "valence", "arousal", "danceability", "mood_party", "mood_happy", "mood_sad",
    "mood_relaxed", "mood_aggressive", "voice", "sound_acoustic",
}  # fmt: skip
FEEL = (
    Trait("danceability", "Danceability", "less danceable", "more danceable", "danceability"),
    Trait("valence", "Positivity", "gloomy", "cheerful", "valence"),
    Trait("arousal", "Excitement", "calm", "exciting", "arousal"),
    Trait("party", "Party", "for listening", "for a party", "mood_party"),
    Trait("happy", "Happy", "not happy", "happy", "mood_happy"),
    Trait("sad", "Sad", "not sad", "sad", "mood_sad"),
    Trait("relaxed", "Relaxed", "tense", "relaxed", "mood_relaxed"),
    Trait("aggressive", "Aggressive", "gentle", "aggressive", "mood_aggressive"),
    Trait("dark", "Dark", "light", "dark", "theme:dark"),
    Trait("dreamy", "Dreamy", "down to earth", "dreamy", "theme:dream"),
    Trait("emotional", "Emotional", "cool", "emotional", "theme:emotional"),
    Trait("groovy", "Groovy", "straight", "groovy", "theme:groovy"),
)
SOUND = (
    Trait("voice", "Vocals", "instrumental", "vocal", "voice"),
    Trait("acoustic", "Acoustic", "electronic", "acoustic", "sound_acoustic"),
    Trait("loudness", "Loudness", "quiet", "loud", "lufs"),
    Trait("bass", "Bass", "bass comes and goes", "bass all the time", "wave:bass"),
    Trait("contrast", "Dynamics", "steady", "ups and downs", "wave:contrast"),
    Trait("busy", "Busyness", "sparse", "busy", "tempo_key:onset_density"),
    Trait("bright", "Brightness", "muffled", "bright", "tempo_key:brightness_hz"),
)
# Measured from the audio by core/character.py (D-098), without any model.
GROOVE = (
    Trait("swing", "Swing", "straight", "shuffled", "character:swing"),
    Trait("straight", "Kick on every beat", "broken beat", "every beat", "character:straight"),
    Trait("clap", "Clap", "no clap", "strong clap", "character:clap"),
    Trait("off_beat_hats", "Off-beat hats", "on beat", "off beat", "character:off_beat_hats"),
    Trait("sixteenths", "Sixteenth hats", "few", "many", "character:sixteenths"),
    Trait("triplets", "Triplets", "none", "many", "character:triplets"),
    Trait("density", "Percussion", "few hits", "many hits", "character:density"),
    Trait("pumping", "Pumping", "even", "pumping", "character:pumping"),
    Trait("syncope", "Syncopation", "on the beat", "between the beats", "character:syncope"),
    Trait("loop", "Same every bar", "always different", "like a loop", "character:loop"),
    Trait("gate", "Chopped tones", "flowing", "in sixteenths", "character:gate"),
)
BASS = (
    Trait("sub", "Sub weight", "light", "heavy", "character:sub"),
    Trait("bass_fill", "Rumble", "gaps between kicks", "rumbling through", "character:bass_fill"),
    Trait("bass_notes", "Bass notes", "one note", "many notes", "character:bass_notes"),
    Trait("off_beat_bass", "Off-beat bass", "on beat", "off beat", "character:off_beat_bass"),
    Trait("kick_weight", "Kick up front", "in the mix", "up front", "character:kick_weight"),
)
TONES = (
    Trait("melodic", "Melodic", "drums", "melodies", "character:melodic"),
    Trait("fast_notes", "Fast notes", "long notes", "arpeggios", "character:fast_notes"),
    Trait("acid", "Moving filter", "still", "like acid", "character:acid"),
    Trait("harmony", "Chord changes", "stays on one", "changes a lot", "character:harmony"),
    Trait("major", "Major or minor", "minor", "major", "character:major"),
    Trait("tension", "Tension", "clean chords", "rubbing notes", "character:tension"),
    Trait("height", "Low or high tones", "low tones", "high tones", "character:height"),
    Trait("pitched", "Clear pitches", "blurred", "clear", "character:pitched"),
    Trait("warmth", "Warmth", "thin", "warm", "character:warmth"),
    Trait("presence", "Presence", "in the back", "up front", "character:presence"),
    Trait("air", "Air", "closed", "airy", "character:air"),
    Trait("noise", "Noise", "clear tones", "noisy", "character:noise"),
    Trait("punch", "Punch", "squashed", "punchy", "character:punch"),
    Trait("width", "Width", "narrow", "wide", "character:width"),
)
COURSE = (
    Trait("change", "Hypnotic or changing", "hypnotic", "always new", "character:change"),
    Trait("filter", "Filter rides", "none", "wide", "character:filter"),
    Trait("drop_jump", "Drop impact", "smooth", "huge", "character:drop_jump"),
    Trait("without_bass", "Without bass", "always bass", "long breaks", "character:without_bass"),
    Trait("riser", "Risers", "no build-up", "huge build-ups", "character:riser"),
    Trait("break_level", "Full breaks", "empty breaks", "full breaks", "character:break_level"),
    Trait("loudness_range", "Quiet to loud", "even", "wide range", "character:loudness_range"),
    Trait("peak_at", "Loudest moment", "early", "late", "character:peak_at"),
)
# Learned from the user's own answers (core/ear.py, D-108); empty until they switch it on.
OWN = (Trait("peak_time", "Your peak time", "warm-up", "peak time", "own:peak"),)
TRAITS = (*FEEL, *SOUND, *GROOVE, *BASS, *TONES, *COURSE, *OWN)
KEYS = tuple(t.key for t in TRAITS)
MEASURED = tuple(t.key for t in TRAITS if t not in OWN)


def _themes(blob: bytes | None, wanted: list[int]) -> list[float]:
    import numpy as np

    from cratewise.analyzers.sound import MAGIC, SIZES

    if blob is None or len(blob) != len(MAGIC) + 2 * sum(SIZES) or not blob.startswith(MAGIC):
        return [np.nan] * len(wanted)
    tail = np.frombuffer(blob, "<f2", offset=len(MAGIC) + 2 * (SIZES[0] + SIZES[1]))
    return [float(tail[i]) for i in wanted]


def wave_shape(blob: bytes | None) -> tuple[float, float]:
    """From the small waveform: how much of the song has its full bass, and how far its quiet
    parts are from its loud ones."""
    import numpy as np

    from cratewise.analyzers.waveform import from_blob

    try:
        w = from_blob(blob or b"")
    except ValueError:
        return np.nan, np.nan
    step = max(1, w.points // 100)  # single beats don't count, parts of the song do
    bands = np.stack([w.low, w.mid, w.high]).astype(np.float64) / 255
    bands = bands[:, : w.points // step * step].reshape(3, -1, step).mean(axis=2)
    level = np.sort(bands.mean(axis=0))
    last = len(level) - 1
    return float(bands[0].mean()), float(level[int(last * 0.9)] - level[int(last * 0.15)])


def _raw(conn: sqlite3.Connection) -> tuple[list[int], Floats]:
    import numpy as np

    from cratewise.core.labels import THEMES

    plain = [t.source for t in TRAITS if ":" not in t.source]
    themes = [THEMES.index(t.source[6:]) for t in TRAITS if t.source.startswith("theme:")]
    heard = [t.source[10:] for t in TRAITS if t.source.startswith("tempo_key:")]
    numbers_of = [t.source[10:] for t in TRAITS if t.source.startswith("character:")]
    order = [
        *(k for k in MEASURED if ":" not in _SOURCE[k]),
        *(k for k in MEASURED if _SOURCE[k].startswith("theme:")),
        *(k for k in MEASURED if _SOURCE[k].startswith("tempo_key:")),
        "bass",
        "contrast",
        *(k for k in MEASURED if _SOURCE[k].startswith("character:")),
    ]
    ids: list[int] = []
    rows: list[list[float]] = []
    cur = conn.cursor()
    cur.row_factory = None
    for tid, sound, wave, character, *values in cur.execute(
        "SELECT t.id, s.data, w.data, c.extra"
        + "".join(f", t.{c}" for c in plain)
        + "".join(f", json_extract(r.extra, '$.energy_raw.{h}')" for h in heard)
        + " FROM tracks t"
        " LEFT JOIN track_blobs s ON s.track_id = t.id AND s.name = 'sound'"
        " LEFT JOIN track_blobs w ON w.track_id = t.id AND w.name = 'waveform'"
        " LEFT JOIN analysis_runs r ON r.track_id = t.id AND r.analyzer = 'tempo_key'"
        "   AND r.status = 'ok'"
        " LEFT JOIN analysis_runs c ON c.track_id = t.id AND c.analyzer = 'character'"
        "   AND c.status = 'ok'"
        " WHERE t.status IN ('present', 'cloud_only') ORDER BY t.id"
    ):
        numbers = [np.nan if v is None else float(v) for v in values]
        n = len(plain)
        ids.append(int(tid))
        seen = json.loads(character) if character else {}
        measured = [float(seen.get(k, np.nan)) for k in numbers_of]
        rows.append(
            [*numbers[:n], *_themes(sound, themes), *numbers[n:], *wave_shape(wave), *measured]
        )
    table = np.array(rows, dtype=np.float64).reshape(len(ids), len(MEASURED))
    return ids, table[:, [order.index(k) for k in MEASURED]]


_SOURCE = {t.key: t.source for t in TRAITS}


def update(conn: sqlite3.Connection) -> int:
    """Place every song again. Returns in how many songs something is known."""
    import numpy as np

    from cratewise.core import ear
    from cratewise.core.energy import percentiles

    ids, table = _raw(conn)
    ranks = np.full(table.shape, np.nan)
    for i in range(table.shape[1]):
        known = np.isfinite(table[:, i])
        if known.any():
            ranks[known, i] = percentiles(table[known, i])
    rows: list[list[Any]] = [
        [tid, *(None if np.isnan(v) else round(float(v), 4) for v in row)]
        for tid, row in zip(ids, ranks, strict=True)
        if np.isfinite(row).any()
    ]
    with transaction(conn):
        conn.execute("DELETE FROM track_traits")
        conn.executemany(
            f"INSERT INTO track_traits (track_id, {', '.join(MEASURED)})"
            f" SELECT ?1, {', '.join(f'?{i + 2}' for i in range(len(MEASURED)))}"
            " WHERE EXISTS (SELECT 1 FROM tracks WHERE id = ?1)",
            rows,
        )
    ear.update(conn)
    return len(rows)


def ensure(conn: sqlite3.Connection) -> None:
    """For a library analyzed before this existed: once, when the program starts."""
    if conn.execute("SELECT 1 FROM track_traits LIMIT 1").fetchone():
        return
    if conn.execute("SELECT 1 FROM tracks WHERE bpm IS NOT NULL LIMIT 1").fetchone():
        update(conn)


def of_track(conn: sqlite3.Connection, track_id: int) -> list[dict[str, Any]]:
    """Everything known about one song, for its panel."""
    row = conn.execute("SELECT * FROM track_traits WHERE track_id = ?", (track_id,)).fetchone()
    if row is None:
        return []
    return [
        {"key": t.key, "name": t.name, "low": t.low, "high": t.high, "rank": row[t.key]}
        for t in TRAITS
        if row[t.key] is not None
    ]
