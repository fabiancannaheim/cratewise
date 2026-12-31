"""What is commonly known about genres (D-132): what is a kind of what, other spellings, words that
mean two things, and words that are no genres at all.

Which of them are the mother genres, the shelves of a record shop, stands in MOTHERS.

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
House: Big Room = Mainstage; Gqom; Speed House; Piano House
Techno: Minimal Techno; Dub Techno; Deep Techno; Hardgroove Techno = Hardgroove; Schranz
Trance: Hard Trance; Tech Trance; Uplifting Trance; Neo Trance; Vocal Trance; Dream Trance
Psytrance: Goa Trance
Breaks & Bass: Breaks; Grime; Bassline; Future Bass; Footwork = Juke, Footwork / Juke; Midtempo
UK Garage: 2-Step = 2-Step Garage, 2 Step; Speed Garage; Future Garage
Dubstep: Brostep; Riddim
Drum & Bass: Jungle; Liquid Funk = Liquid Drum & Bass; Neurofunk; Jump Up; Techstep; Halftime
Breakbeat: Big Beat; Progressive Breaks; Nu Skool Breaks
Electronic: Hard Dance; Synth-Pop = Synthpop; Industrial; Eurodance; Moombahton
Electronic: Experimental = Abstract, Avantgarde; Dance-Punk
Experimental: Noise; Musique Concrète; Sound Collage
Industrial: EBM; Dark Electro; Industrial Rock; Power Electronics
Hard Dance: Hardstyle; Hardcore; Hands Up; Jumpstyle
Hardcore: Gabber; Happy Hardcore; Speedcore; Breakcore; Frenchcore
Electronica: Glitch; Folktronica; Synthwave = Retrowave; Chillwave; Vaporwave
Electronica: Broken Beat = Broken Beat / Nu Jazz
Ambient: Dark Ambient; Drone; New Age; Berlin School = Berlin-School; Field Recording
Downtempo: Nu Jazz = Future Jazz, Jazzdance; Acid Jazz
Disco & Nu Disco: Italo Disco; Euro Disco; Hi-NRG; Cosmic Disco = Space Disco
Hip-Hop: Boom Bap; Conscious Hip-Hop = Conscious, Conscious Rap; Gangsta Rap = Gangsta
Hip-Hop: Jazz Rap = Jazzy Hip-Hop; Hardcore Hip-Hop; Pop Rap; G-Funk; Trap; Cloud Rap; Drill
Hip-Hop: Underground Hip-Hop = Underground Rap; Southern Hip-Hop = Southern Rap; Crunk; Grime
Hip-Hop: West Coast Hip-Hop; East Coast Hip-Hop; German Hip-Hop = Deutschrap; Horrorcore
Hip-Hop: Lo-Fi Hip-Hop; Turntablism; Instrumental Hip-Hop; Thug Rap; French Hip-Hop
Hip-Hop: Alternative Hip-Hop; Old School Hip-Hop; Phonk; Bounce
R&B: Rhythm & Blues; Contemporary R&B = RnB/Swing; Neo Soul; New Jack Swing; Alternative R&B
Soul: Neo Soul; Gospel; Soul-Jazz; Motown; Northern Soul; Southern Soul; Philly Soul
Funk: Boogie; P-Funk; Go-Go; Jazz-Funk; Afro-Funk
Pop: Synth-Pop; Europop; Ballad; Schlager; Chanson; K-Pop; J-Pop; Teen Pop; City Pop
Pop: Art Pop; Dream Pop; Hyperpop; Traditional Pop; Adult Contemporary; Power Pop; Latin Pop
Rock & Indie: Rock; Metal = Heavy Metal; Punk = Punk Rock
Rock: Indie Rock = Indie; Alternative Rock = Alternative; Classic Rock; Hard Rock; Blues Rock
Rock: New Wave; Rock & Roll = Rockabilly; Psychedelic Rock; Folk Rock; Shoegaze; Post-Rock
Rock: Progressive Rock = Prog Rock; Pop Rock; Grunge; Krautrock; Art Rock; Garage Rock
Rock: Glam Rock; Soft Rock; Southern Rock; Surf Rock = Surf; Stoner Rock; Britpop; Math Rock
Rock: Post-Punk; Gothic Rock; Country Rock; Industrial Rock; Funk Rock; Rap Rock
Metal: Thrash Metal = Thrash; Death Metal; Black Metal; Doom Metal; Power Metal; Nu Metal
Metal: Metalcore; Progressive Metal; Folk Metal; Symphonic Metal; Speed Metal; Glam Metal
Metal: Sludge Metal; Groove Metal; Grindcore; Gothic Metal; Industrial Metal
Punk: Hardcore Punk; Pop Punk; Post-Punk; Emo; Ska Punk; Post-Hardcore; Oi; Dance-Punk
Jazz: Swing = Big Band; Bebop = Bop; Hard Bop; Cool Jazz; Modal Jazz = Modal; Fusion = Jazz Fusion
Jazz: Soul-Jazz; Latin Jazz; Nu Jazz; Acid Jazz; Free Jazz; Smooth Jazz; Vocal Jazz; Dixieland
Jazz: Gypsy Jazz; Spiritual Jazz; Jazz-Funk; Contemporary Jazz; Ragtime
Blues: Blues Rock; Electric Blues; Delta Blues; Chicago Blues; Country Blues; Texas Blues
Reggae & Dub: Reggae; Dub; Dancehall; Ska; Roots Reggae; Rocksteady; Lovers Rock; Ragga
Folk & Country: Folk; Country
Folk: Singer-Songwriter; Neofolk; Indie Folk; Folk Rock; Celtic; Traditional Folk
Folk: Contemporary Folk; Klezmer
Country: Bluegrass; Americana; Honky Tonk; Outlaw Country; Alternative Country; Country Rock
Country: Contemporary Country; Western Swing
Classical & Soundtrack: Classical; Soundtrack = Score
Soundtrack: Video Game Music; Musical = Show Tunes
Classical: Modern Classical = Neo-Classical; Baroque; Romantic; Opera; Choral; Chamber Music
Classical: Renaissance; Symphony; Impressionist; Contemporary Classical; Medieval; Early Music
Latin: Salsa; Reggaeton; Cumbia; Tango; Bachata; Merengue; Mambo; Bolero; Son; Latin Pop
Latin: Cha-Cha; Latin Jazz; Mariachi; Ranchera; Boogaloo; Dembow; Guaracha
World & Latin: African; Caribbean; Indian; Arabic; Flamenco; Balkan; Fado; Polka
African: Afrobeat; Afrobeats; Highlife; Soukous; Kizomba; Kuduro; Kwaito; Ethio-Jazz
Indian: Bollywood; Bhangra; Indian Classical; Qawwali
Caribbean: Calypso; Soca; Zouk; Kompa
Arabic: Rai
Brazilian: Bossa Nova; Samba; Baile Funk = Funk Carioca, Brazilian Funk; MPB; Forró = Forro
"""

# The shelves of a record shop (D-152): the genres people name first when asked what they play. The
# worlds above them, like "Electronic" or "Rock & Indie", say too little; everything else is a kind
# of one of these. With one line on where each comes from.
MOTHERS: dict[str, str] = {
    "House": "Chicago, early 1980s: the straight kick that disco left behind",
    "Techno": "Detroit, mid-1980s: machines, repetition, drive",
    "Trance": "Germany, around 1990: long builds and melodies",
    "Drum & Bass": "UK, early 1990s: fast breakbeats over deep bass",
    "Breaks & Bass": "UK: broken beats and heavy bass, from breakbeat to garage and dubstep",
    "Electro": "New York, early 1980s: drum machines and broken beats",
    "Hard Dance": "Netherlands and Germany, 1990s: fast, hard kicks",
    "Disco & Nu Disco": "New York, early 1970s, and what later grew out of it",
    "Downtempo": "UK, around 1990: slow beats to listen to",
    "Ambient": "UK, 1970s: space and texture instead of a beat",
    "Electronica": "UK, 1990s: electronic music more for listening than for dancing",
    "Experimental": "Sound itself is the subject; no rules",
    "Industrial": "UK, mid-1970s: noise, metal and machines",
    "Hip-Hop": "The Bronx, New York, 1973: rap, breaks and samples",
    "R&B": "USA: the modern, sung side of soul and hip-hop",
    "Soul": "USA, 1950s: gospel voices, rhythm and blues",
    "Funk": "USA, mid-1960s: the groove comes first",
    "Pop": "Songs made to be sung along to, in the sound of every decade",
    "Rock": "USA and UK, from the 1950s: guitars, bass and drums",
    "Metal": "UK, around 1970: rock at its loudest and heaviest",
    "Punk": "New York and London, mid-1970s: short, fast and direct",
    "Jazz": "New Orleans, around 1900: swing and improvisation",
    "Blues": "The American South, late 1800s: the root of nearly everything here",
    "Reggae & Dub": "Jamaica, 1960s: from ska to reggae, dub and dancehall",
    "Folk": "Songs handed down, and those who still write that way",
    "Country": "The American South, 1920s: stories, guitars and fiddles",
    "Classical": "Europe: composed music from the Middle Ages to today",
    "Soundtrack": "Music for films and series",
    "Latin": "Cuba, the Caribbean and Latin America: salsa, cumbia, reggaeton",
    "Brazilian": "Brazil: samba, bossa nova and baile funk",
    "African": "Africa: from highlife and afrobeat to afrobeats",
    "Caribbean": "Trinidad, Haiti and the French islands: calypso, soca, zouk",
    "Indian": "India: from ragas to Bollywood",
    "Arabic": "North Africa and the Middle East",
}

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


@lru_cache(maxsize=4096)
def mothers(raw: str) -> tuple[str, ...]:
    """The mother genres this is a kind of, or is itself: the closest one on every way up. None for
    a world ("Electronic") and for what nobody knows."""
    name = written(raw)
    if name in MOTHERS:
        return (name,)
    if name is not None and wider(name):
        out = dict.fromkeys(m for w in wider(name) for m in mothers(w))
        # Reached on two ways, one through the other: the closer one says enough.
        return tuple(m for m in out if not any(m != o and _under(o, m) for o in out))
    if name is not None:
        return ()
    names = list(MOTHERS)
    at = {normalize(n): i for i, n in enumerate(names)}
    return tuple(names[i] for i in genre_reference.wider(raw, at))


def _under(child: str, parent: str) -> bool:
    return any(w == parent or _under(w, parent) for w in wider(child))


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
