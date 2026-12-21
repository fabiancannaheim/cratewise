"""Musical keys: names, Camelot codes (Mixed In Key / Rekordbox "alphanumeric") and
Open Key (Traktor), plus parsing of whatever is written in key tags."""

from __future__ import annotations

import re

PITCHES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
FLATS = {"Db": "C#", "Eb": "D#", "Gb": "F#", "Ab": "G#", "Bb": "A#", "Cb": "B", "Fb": "E"}
# Camelot number per tonic pitch class.
_MAJOR_CAMELOT = {0: 8, 7: 9, 2: 10, 9: 11, 4: 12, 11: 1, 6: 2, 1: 3, 8: 4, 3: 5, 10: 6, 5: 7}
_MINOR_CAMELOT = {9: 8, 4: 9, 11: 10, 6: 11, 1: 12, 8: 1, 3: 2, 10: 3, 5: 4, 0: 5, 7: 6, 2: 7}
# Nicer spelling for display: flats where DJs usually see them.
_DISPLAY = {"C#": "Db", "D#": "Eb", "G#": "Ab", "A#": "Bb"}
_DISPLAY_MINOR = {"D#": "Eb", "A#": "Bb"}


def key_name(pitch: int, minor: bool) -> str:
    """(9, True) -> 'A minor'; (1, False) -> 'Db major'."""
    p = PITCHES[pitch % 12]
    p = (_DISPLAY_MINOR if minor else _DISPLAY).get(p, p)
    return f"{p} {'minor' if minor else 'major'}"


def camelot(pitch: int, minor: bool) -> str:
    """(9, True) -> '8A' (A minor); (0, False) -> '8B' (C major)."""
    table = _MINOR_CAMELOT if minor else _MAJOR_CAMELOT
    return f"{table[pitch % 12]}{'A' if minor else 'B'}"


def open_key(code: str) -> str:
    """Camelot '8A' -> Open Key '1m'; '8B' -> '1d'."""
    n, letter = int(code[:-1]), code[-1]
    return f"{(n - 8) % 12 + 1}{'m' if letter == 'A' else 'd'}"


def from_camelot(code: str) -> tuple[int, bool]:
    n, minor = int(code[:-1]), code[-1].upper() == "A"
    table = _MINOR_CAMELOT if minor else _MAJOR_CAMELOT
    pitch = next(p for p, c in table.items() if c == n)
    return pitch, minor


_CAMELOT_RE = re.compile(r"^(1[0-2]|0?[1-9])\s*([ABab])$")
_OPEN_KEY_RE = re.compile(r"^(1[0-2]|0?[1-9])\s*([mdMD])$")
_NAME_RE = re.compile(
    r"^([A-Ga-g])\s*([#♯b♭]?)\s*(m|min|minor|maj|major|dur|moll)?$", re.IGNORECASE
)


def parse_key(text: str | None) -> str | None:
    """Camelot code for a key written in a tag ("Am", "A minor", "8A", "1m", "F#m",
    "Bbmaj" …), or None if it can't be understood."""
    if not text:
        return None
    t = text.strip()
    if m := _CAMELOT_RE.match(t):
        return f"{int(m.group(1))}{m.group(2).upper()}"
    if m := _OPEN_KEY_RE.match(t):
        n, letter = int(m.group(1)), m.group(2).lower()
        return f"{(n + 6) % 12 + 1}{'A' if letter == 'm' else 'B'}"
    if m := _NAME_RE.match(t.replace("-", " ").replace("  ", " ")):
        letter = m.group(1).upper()
        acc = m.group(2).replace("♯", "#").replace("♭", "b")
        quality = (m.group(3) or "").lower()
        name = letter + acc
        name = FLATS.get(name, name)
        if name not in PITCHES:
            return None
        minor = quality in ("m", "min", "minor", "moll")
        return camelot(PITCHES.index(name), minor)
    return None


def compatible(a: str, b: str) -> bool:
    """Harmonic mixing: same code, ±1 on the wheel, or relative major/minor."""
    na, la = int(a[:-1]), a[-1]
    nb, lb = int(b[:-1]), b[-1]
    if la == lb:
        return (na - nb) % 12 in (0, 1, 11)
    return na == nb
