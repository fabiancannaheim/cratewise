"""What is commonly known about genres (D-132): what is a kind of what, other spellings, words that
mean two things, and words that are no genres at all.

Three layers, the closest first: the first tree (core/genre_seed.py), the list below, and Wikidata
(core/genre_reference.py) for everything else. It only ever proposes: the user's tree wins."""

from __future__ import annotations

import re
from collections.abc import Mapping
from functools import lru_cache

from cratewise.core import genre_reference
from cratewise.core.genre_seed import TREE
from cratewise.core.genres import normalize

# wider genre: kinds of it (= other names). A genre with two wider ones stands in both lines.
_KINDS = """
House: Garage House; French House = Filter House; Chicago House; Ghetto House; Hard House
House: Euro House; Hip-House; Ambient House; Future House; Latin House; Italo House; Slap House
House: Big Room = Mainstage
Techno: Minimal Techno; Dub Techno; Deep Techno; Hardgroove Techno = Hardgroove; Schranz
Trance: Hard Trance; Tech Trance; Uplifting Trance; Neo Trance; Vocal Trance
Psytrance: Goa Trance
Breaks & Bass: Breaks; Grime; Bassline; Future Bass; Footwork = Juke, Footwork / Juke
Drum & Bass: Jungle; Liquid Funk = Liquid Drum & Bass
Breakbeat: Big Beat; Progressive Breaks
Electronic: Hard Dance; Synth-Pop = Synthpop; Synthwave = Retrowave; EBM; Industrial; Eurodance
Electronic: Vaporwave; Chillwave; Experimental = Abstract, Avantgarde; Dance-Punk; Moombahton
Hard Dance: Hardstyle; Hardcore; Hands Up; Jumpstyle
Hardcore: Gabber; Happy Hardcore; Speedcore; Breakcore
Electronica: Glitch; Folktronica; Broken Beat = Broken Beat / Nu Jazz
Ambient: Dark Ambient; Drone; New Age; Berlin School = Berlin-School; Field Recording
Downtempo: Nu Jazz = Future Jazz, Jazzdance; Acid Jazz
Disco & Nu Disco: Italo Disco; Euro Disco; Hi-NRG
Hip-Hop: Boom Bap; Conscious Hip-Hop = Conscious, Conscious Rap; Gangsta Rap = Gangsta
Hip-Hop: Jazz Rap = Jazzy Hip-Hop; Hardcore Hip-Hop; Pop Rap; G-Funk; Trap; Cloud Rap; Drill
Hip-Hop: Underground Hip-Hop = Underground Rap; Southern Hip-Hop = Southern Rap; Crunk; Grime
Hip-Hop: West Coast Hip-Hop; East Coast Hip-Hop; German Hip-Hop = Deutschrap; Horrorcore
Hip-Hop: Lo-Fi Hip-Hop; Turntablism; Instrumental Hip-Hop; Thug Rap
R&B: Contemporary R&B = RnB/Swing; Neo Soul; New Jack Swing
Soul: Neo Soul; Gospel; Soul-Jazz
Funk, Soul & Disco: Boogie; Rhythm & Blues
Pop: Synth-Pop; Europop; Pop Rock; Ballad; Schlager; Chanson; K-Pop; J-Pop
Rock & Indie: Rock; Indie Rock; Alternative Rock; Classic Rock; Hard Rock; Blues Rock; New Wave
Rock & Indie: Post-Punk; Punk; Metal = Heavy Metal; Rock & Roll; Psychedelic Rock; Folk Rock
Rock & Indie: Shoegaze; Post-Rock; Progressive Rock = Prog Rock; Pop Rock; Grunge; Krautrock
Jazz: Swing; Bebop; Fusion; Soul-Jazz; Latin Jazz; Nu Jazz; Acid Jazz; Free Jazz
Blues: Blues Rock; Electric Blues
Reggae & Dub: Reggae; Dub; Dancehall; Ska; Roots Reggae
Folk & Country: Folk; Country; Neofolk; Singer-Songwriter
Classical & Soundtrack: Classical; Modern Classical; Soundtrack = Score; Video Game Music
World & Latin: Salsa; Reggaeton; Cumbia; Afrobeats; Tango; Flamenco
Brazilian: Bossa Nova; Samba; Baile Funk
"""

# Words that stand in a genre field and are none.
_NO_GENRES = (
    "Other", "Genre", "Misc", "Miscellaneous", "Unknown", "Various", "Game", "Interview", "Vocal",
    "Vocals", "Instrumental", "Acapella", "A Cappella", "Cut-up/DJ", "DJ Tools", "DJ Tool", "Mixed",
    "Mixes", "Remix", "Non-Music", "Spoken Word", "Sound Effects", "Special Effects", "Promotional",
    "None", "Default", "Music",
)  # fmt: skip

# One word, two worlds: which genre it can mean, and what that is.
MEANINGS: dict[str, tuple[tuple[str, str], ...]] = {
    "Downtempo": (
        ("Downtempo", "calm music to listen to, like chill-out and trip-hop"),
        ("Slow House", "slow music to dance to, about 90 to 112 BPM"),
    ),
    "Minimal": (
        ("Minimal / Microhouse", "stripped-down house with small sounds and a groove"),
        ("Minimal Techno", "stripped-down techno, colder and more machine-like"),
    ),
    "Electro": (
        ("Electro", "broken beats and machine sounds, as from Detroit"),
        ("Electro House", "house with a loud, distorted bass"),
    ),
    "Garage": (
        ("UK Garage", "shuffled beats from London"),
        ("Garage House", "soulful house from New York"),
    ),
    "Trap": (
        ("Trap", "hip-hop with rattling hi-hats"),
        ("Breaks & Bass", "electronic festival music with big drops"),
    ),
    "Hardcore": (
        ("Hardcore", "very fast, distorted electronic music"),
        ("Punk", "loud, fast guitar music"),
    ),
}


@lru_cache(maxsize=1)
def _known() -> tuple[dict[str, str], dict[str, tuple[str, ...]]]:
    """Spelling -> how it is written here; that -> the wider genres."""
    called: dict[str, str] = {}
    wider: dict[str, list[str]] = {}
    for s in TREE:
        for n in (s.name, *s.aliases):
            called[normalize(n)] = s.name
        wider[s.name] = list(s.parents)
    for line in _KINDS.strip().splitlines():
        parent, _, kinds = line.partition(": ")
        called.setdefault(normalize(parent), parent)
        wider.setdefault(parent, [])
        for kind in kinds.split("; "):
            name, _, also = kind.partition(" = ")
            for n in (name, *filter(None, also.split(", "))):
                called.setdefault(normalize(n), name)
            above = wider.setdefault(name, [])
            if parent not in above:
                above.append(parent)
    return called, {n: tuple(w) for n, w in wider.items()}


_NOTHING = frozenset(normalize(n) for n in _NO_GENRES)


def no_genre(raw: str) -> bool:
    return normalize(raw) in _NOTHING


def written(raw: str) -> str | None:
    """How this genre is usually written; None: not in the lists here."""
    return _known()[0].get(normalize(raw))


def part_of(raw: str) -> str | None:
    """The genre in a name with more to it: "Conscious Hip-Hop/Rap", "General Hip Hop"."""
    for part in re.split(r"\s*[/\\|]\s*", raw):
        if name := written(part):
            return name
    words = normalize(raw).split()
    return next((n for i in range(1, len(words)) if (n := written(" ".join(words[i:])))), None)


def wider(name: str) -> tuple[str, ...]:
    return _known()[1].get(written(name) or "", ())


def names() -> list[str]:
    return sorted(_known()[1], key=str.casefold)


def above(raw: str, own: Mapping[str, int]) -> list[int]:
    """The closest of the user's genres (spelling -> number) that this is a kind of."""
    level = list(wider(raw))
    seen = set(level)
    while level:
        hits = [own[normalize(n)] for n in level if normalize(n) in own]
        if hits:
            return list(dict.fromkeys(hits))
        level = [w for n in level for w in wider(n) if w not in seen]
        seen |= set(level)
    return genre_reference.wider(raw, own)


def is_kind_of(child: str, parent: str) -> bool:
    """Common knowledge says so, over however many steps."""
    seen: set[str | None] = set()
    level, goal = {written(child)}, written(parent)
    while level := level - seen - {None}:
        if goal in level and written(child) != goal:
            return True
        seen |= level
        level = {written(w) for n in level for w in wider(n or "")}
    target = normalize(parent)
    return genre_reference.wider(child, {target: 1}) == [1] and normalize(child) != target
