"""The build-up of a song as a new, empty Ableton Live set: its tempo, and a marker at each part.

Made from the empty set Ableton Live itself ships with, so it fits the installed version. That file
is only read, and no project of the user is ever opened or changed (D-102)."""

from __future__ import annotations

import gzip
import os
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from xml.sax.saxutils import quoteattr

from cratewise.core.playlist_export import safe_filename

NAMES = {
    "intro": "Intro", "groove": "Groove", "break": "Break", "build": "Build-up", "drop": "Drop",
    "outro": "Outro",
}  # fmt: skip
EMPTY = "Templates/DefaultLiveSet.als"
TEMPO_MIN, TEMPO_MAX = 20, 999  # what Live accepts

MARKER = """
				<Locator Id="{}">
					<LomId Value="0" />
					<Time Value="{}" />
					<Name Value={} />
					<Annotation Value="" />
					<IsSongStart Value="false" />
				</Locator>"""


class LiveSetError(Exception):
    """Told to the user as it is."""


def _version(path: Path) -> list[int]:
    folder = next((p for p in path.parts if p.startswith(("Live ", "Ableton Live"))), "")
    return [int(n) for n in re.findall(r"\d+", folder)]


def empty_set() -> Path | None:
    """The empty set of the newest Ableton Live on this computer."""
    if "CRATEWISE_LIVE_SET" in os.environ:  # for the tests: never this computer's own
        path = Path(os.environ["CRATEWISE_LIVE_SET"])
        return path if path.is_file() else None
    windows = Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Ableton"
    found = [
        *windows.glob(f"Live */Resources/Builtin/{EMPTY}"),
        *Path("/Applications").glob(f"Ableton Live*.app/Contents/App-Resources/Builtin/{EMPTY}"),
    ]
    return max(found, key=_version, default=None)


def markers(parts: Sequence[dict[str, Any]]) -> list[tuple[int, str]]:
    """Beat and name of each part, and of the end. The set starts with the first whole bar."""
    out, bar = [], 0
    for p in parts:
        bars = f"{p['bars']} bar{'' if p['bars'] == 1 else 's'}"
        out.append((bar * 4, f"{NAMES[p['kind']]}, {bars}{'' if p['bass'] else ', no bass'}"))
        bar += p["bars"]
    return [*out, (bar * 4, "End")] if out else []


def _once(pattern: str, new: str, text: str) -> str:
    """Replaces the one place that matches. Anything else means a Live this doesn't know."""
    text, n = re.subn(pattern, lambda _: new, text, flags=re.DOTALL)
    if n != 1:
        raise LiveSetError("Cratewise doesn't know how this version of Ableton Live saves sets.")
    return text


def build(empty: bytes, bpm: float, marks: Sequence[tuple[int, str]]) -> bytes:
    """The bytes of the new set. Everything but tempo and markers stays as Live made it."""
    if not TEMPO_MIN <= bpm <= TEMPO_MAX:
        raise LiveSetError("This song has no tempo that Ableton Live can use.")
    try:
        text = (gzip.decompress(empty) if empty[:2] == b"\x1f\x8b" else empty).decode("utf-8")
    except (OSError, EOFError, UnicodeDecodeError) as e:
        raise LiveSetError("Ableton Live's empty set can't be read.") from e
    tempo = re.findall(r"<Tempo>.*?</Tempo>", text, re.DOTALL)
    target = re.search(r'<AutomationTarget Id="(\d+)"', tempo[0]) if len(tempo) == 1 else None
    if target is None:
        raise LiveSetError("Cratewise doesn't know how this version of Ableton Live saves sets.")
    text = _once(
        r"<Tempo>.*?</Tempo>",
        re.sub(r'<Manual Value="[^"]*"', f'<Manual Value="{bpm:g}"', tempo[0], count=1),
        text,
    )
    # The tempo is written a second time, as the start of its automation.
    for one in re.findall(r"<AutomationEnvelope Id.*?</AutomationEnvelope>", text, re.DOTALL):
        if f'<PointeeId Value="{target.group(1)}"' in one:
            new = re.sub(r'(<FloatEvent [^>]*Value=)"[^"]*"', rf'\g<1>"{bpm:g}"', one)
            text = text.replace(one, new)
    written = "".join(
        MARKER.format(i, beat, quoteattr(name)) for i, (beat, name) in enumerate(marks)
    )
    text = _once(
        r"<Locators>\s*<Locators\s*/>\s*</Locators>",
        f"<Locators>\n\t\t\t<Locators>{written}\n\t\t\t</Locators>\n\t\t</Locators>",
        text,
    )
    return gzip.compress(text.encode("utf-8"))


def of_song(built: dict[str, Any], title: str) -> tuple[str, bytes]:
    """File name and bytes of the set for a song that was heard by `arrangement`."""
    empty = empty_set()
    if empty is None:
        raise LiveSetError("Ableton Live wasn't found on this computer.")
    if not built["parts"] or not built["bpm"]:
        raise LiveSetError(f"No clear beat in {title}, so its parts can't be counted in bars.")
    data = build(empty.read_bytes(), built["bpm"], markers(built["parts"]))
    return safe_filename(f"{title} - structure", "als"), data
