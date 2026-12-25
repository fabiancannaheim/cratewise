"""The first genre tree (docs/PLAN_GENRES.md section 9, accepted 2026-12-25).

Seeded once into an empty database; from then on the user edits it. Each entry:
(name, parents, aliases, bpm hint). Parents must appear earlier in the list.
"""

from __future__ import annotations

from typing import NamedTuple


class Seed(NamedTuple):
    name: str
    parents: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()
    bpm: tuple[int, int] | None = None


E = "Electronic"
H = "House"
T = "Techno"

TREE: tuple[Seed, ...] = (
    Seed(E, (), ("Elektronische Musik", "Electronic Music", "Dance", "Elektronisch")),
    Seed(H, (E,)),
    Seed(T, (E,)),
    Seed("Deep House", (H,)),
    Seed("Tech House", (H,)),
    Seed("Deep Tech", ("Deep House", "Tech House")),
    Seed("Lo-Fi House", ("Deep House",)),
    Seed("Melodic House & Techno", (H, T)),
    Seed("Melodic House", ("Melodic House & Techno",)),
    Seed("Melodic Techno", ("Melodic House & Techno", T)),
    Seed("Progressive House", (H,)),
    Seed("Afro House", (H,)),
    Seed("Afro Tech", ("Afro House",)),
    Seed("Downtempo", (E,), ("Chill Out", "Chillout", "Downbeat")),
    Seed("Organic House", (H, "Downtempo"), ("Organic",)),
    Seed("Minimal / Microhouse", (H, T), ("Minimal", "Microhouse")),
    Seed("Soulful House", (H,)),
    Seed("Disco House", (H,), ("Funky House",)),
    Seed("Jackin House", (H,)),
    Seed("Acid House", (H,)),
    Seed("Electro House", (H,)),
    Seed("Breaks & Bass", (E,), ("Bass",)),
    Seed("Bass House", (H, "Breaks & Bass")),
    Seed("Amapiano", (H,)),
    Seed("Tribal House", (H,)),
    Seed(
        "Slow House",
        (H,),
        ("Schneckno", "Keta Pop", "Slow-mo House", "Downtempo House"),
        (88, 112),
    ),
    Seed("Peak Time / Driving Techno", (T,), ("Techno (Peak Time / Driving)",)),
    Seed("Raw / Deep / Hypnotic Techno", (T,), ("Techno (Raw / Deep / Hypnotic)",)),
    Seed("Hard Techno", (T,)),
    Seed("Acid Techno", (T,)),
    Seed("Detroit Techno", (T,)),
    Seed("Industrial Techno", (T,)),
    Seed("Indie Dance", (E,)),
    Seed("Dark Disco", ("Indie Dance",)),
    Seed("Disco & Nu Disco", (E,), ("Nu Disco / Disco",)),
    Seed("Nu Disco", ("Disco & Nu Disco",)),
    Seed("Funk, Soul & Disco"),
    Seed("Disco", ("Disco & Nu Disco", "Funk, Soul & Disco")),
    Seed("Balearic", ("Downtempo",), ("Café del Mar",)),
    Seed("Lounge", ("Downtempo",)),
    Seed("Trip-Hop", ("Downtempo",)),
    Seed("Electronica", (E,), ("Electronica / IDM",)),
    Seed("IDM", ("Electronica",)),
    Seed("Leftfield", ("Electronica",)),
    Seed("Electro", (E,), ("Electro (Classic / Detroit / Modern)",)),
    Seed("Breakbeat", ("Breaks & Bass",)),
    Seed("UK Garage", ("Breaks & Bass",)),
    Seed("Drum & Bass", ("Breaks & Bass",)),
    Seed("Dubstep", ("Breaks & Bass",)),
    Seed("Trance", (E,)),
    Seed("Progressive Trance", ("Trance",)),
    Seed("Psytrance", ("Trance",)),
    Seed("Ambient", (E,)),
    Seed("Pop"),
    Seed(
        "Dance Pop",
        ("Pop", E),
        ("Dance / Pop", "Dance / Electro Pop", "Electro Pop"),
    ),
    Seed("Indie Pop", ("Pop",)),
    Seed("Hip-Hop & R&B"),
    Seed("Hip-Hop", ("Hip-Hop & R&B",), ("Rap",)),
    Seed("R&B", ("Hip-Hop & R&B",)),
    Seed("Funk", ("Funk, Soul & Disco",)),
    Seed("Soul", ("Funk, Soul & Disco",)),
    Seed("Rock & Indie"),
    Seed("Jazz"),
    Seed("World & Latin"),
    Seed("Latin", ("World & Latin",)),
    Seed("Afrobeat", ("World & Latin",)),
    Seed("Brazilian", ("World & Latin",)),
    Seed("Classical & Soundtrack"),
)

# File-tag names that mean several genres or something scene-specific (section 9, 5.5).
TAG_MAP: dict[str, tuple[str, ...]] = {
    "Organic House / Downtempo": ("Organic House",),
    "Tech House/Deep House": ("Tech House", "Deep House"),
    "Deep House / Tech House": ("Deep House", "Tech House"),
    "Minimal / Deep Tech": ("Minimal / Microhouse", "Deep Tech"),
    # In the user's scene "downtempo" means slow house (section 9.1); other sources keep
    # the shop meaning through the genre name "Downtempo".
    "Downtempo": ("Slow House",),
}
