import pytest

from cratewise.analyzers.titles import FilenameInfo, parse_filename, split_mix, strip_store_marker
from cratewise.core.matching import fold, match_key, normalize_artist, normalize_mix


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Longitude (Original Mix)", ("Longitude", "Original Mix")),
        ("Friends (Detroit Swindle Remix)", ("Friends", "Detroit Swindle Remix")),
        ("Title [Extended Mix]", ("Title", "Extended Mix")),
        (
            "How Does It Feel (Tim Engelhardt Edition)",
            ("How Does It Feel", "Tim Engelhardt Edition"),
        ),
        ("Captain My Captain (Original)", ("Captain My Captain", "Original")),
        ("Beautiful (Original by Pablo Fierro)", ("Beautiful", "Original by Pablo Fierro")),
        ("Bridges (feat. Maurits Colijn)", ("Bridges (feat. Maurits Colijn)", None)),
        ("Song (feat. X) (Dub)", ("Song (feat. X)", "Dub")),
        ("Love (Live At Berghain)", ("Love", "Live At Berghain")),
        ("Track (Part 2)", ("Track (Part 2)", None)),
        ("Dockyard", ("Dockyard", None)),
        ("(Original Mix)", ("(Original Mix)", None)),
        ("Lies (E.T.H (Italy) Remix)", ("Lies", "E.T.H (Italy) Remix")),
        ("Piragua (Original) (Original)", ("Piragua", "Original")),
        (
            "Rorogwela_(Newman (I Love) Extended Remix)",
            ("Rorogwela", "Newman (I Love) Extended Remix"),
        ),
        ("La Llama (Still Burning)_(Dub)", ("La Llama (Still Burning)", "Dub")),
        ("CompuRhythm (Dixon 4/4 Treatment)", ("CompuRhythm", "Dixon 4/4 Treatment")),
        ("Eye Nyam (Henrik Schwarz Blend)", ("Eye Nyam", "Henrik Schwarz Blend")),
        ("Broken (Remix", ("Broken (Remix", None)),
    ],
)
def test_split_mix(title: str, expected: tuple[str, str | None]) -> None:
    assert split_mix(title) == expected


def test_strip_store_marker() -> None:
    assert strip_store_marker("Longitude (Original Mix) *Beatport*") == (
        "Longitude (Original Mix)",
        "beatport",
    )
    assert strip_store_marker('Porcupai (Original Mix) "Beatport*') == (
        "Porcupai (Original Mix)",
        "beatport",
    )
    assert strip_store_marker("Plain") == ("Plain", None)


@pytest.mark.parametrize(
    ("stem", "expected"),
    [
        (
            "13671803_Overtone Earth_(KlangDruide Remix)",
            FilenameInfo(
                title="Overtone Earth",
                mix="KlangDruide Remix",
                beatport_id="13671803",
                store="beatport",
            ),
        ),
        (
            "01 - Fixture Artist - Same Song (Extended Mix)",
            FilenameInfo(
                artist="Fixture Artist", title="Same Song", mix="Extended Mix", track_no=1
            ),
        ),
        (
            "01 Longitude (Original Mix) _Beatport_",
            FilenameInfo(title="Longitude", mix="Original Mix", track_no=1, store="beatport"),
        ),
        ("1-02 I Want You", FilenameInfo(title="I Want You", track_no=2)),
        (
            "Zero 7 feat. José González - Aurora (Alternative Mix)",
            FilenameInfo(
                artist="Zero 7 feat. José González", title="Aurora", mix="Alternative Mix"
            ),
        ),
        ("808 State - Pacific", FilenameInfo(artist="808 State", title="Pacific")),
        ("02 Artist - Title", FilenameInfo(artist="Artist", title="Title", track_no=2)),
        ("Björk – Jóga (Ø Remix)", FilenameInfo(artist="Björk", title="Jóga", mix="Ø Remix")),
        ("Artist_-_Some_Title", FilenameInfo(artist="Artist", title="Some Title")),
        ("Dockyard", FilenameInfo(title="Dockyard")),
        (
            "Amentia - Piragua (Original) (Original) my-free-mp3s.com ",
            FilenameInfo(artist="Amentia", title="Piragua", mix="Original"),
        ),
        ("Toman - Subtly [www.example.net]", FilenameInfo(artist="Toman", title="Subtly")),
        (
            "17035383_Rorogwela_(Newman (I Love) Extended Remix)",
            FilenameInfo(
                title="Rorogwela",
                mix="Newman (I Love) Extended Remix",
                beatport_id="17035383",
                store="beatport",
            ),
        ),
    ],
)
def test_parse_filename(stem: str, expected: FilenameInfo) -> None:
    assert parse_filename(stem) == expected


# ---------------------------------------------------------------------- matching


def test_fold() -> None:
    assert fold("Björk – Jóga!") == "bjork joga"
    assert fold("Røyksopp & Ætheric") == "royksopp aetheric"
    assert fold("  Mr.   Deka  ") == "mr deka"


def test_normalize_artist() -> None:
    assert normalize_artist("Thomas Gandey, KatrinKa") == normalize_artist(
        "KatrinKa & Thomas Gandey"
    )
    assert normalize_artist("Lee Burridge ft. Junior") == "lee burridge"
    assert normalize_artist("The Chemical Brothers") == "chemical brothers"


@pytest.mark.parametrize(
    ("mix", "expected"),
    [
        (None, "original"),
        ("", "original"),
        ("Original Mix", "original"),
        ("original", "original"),
        ("Extended Mix", "extended"),
        ("Radio Edit", "radio edit"),
        ("Dub Mix", "dub"),
        ("Mr. Deka Remix", "mr deka remix"),
    ],
)
def test_normalize_mix(mix: str | None, expected: str) -> None:
    assert normalize_mix(mix) == expected


def test_match_key() -> None:
    a = match_key("Björk feat. X", "Jóga", "Original Mix")
    assert a == match_key("bjork", "JOGA", None) == "bjork|joga|original"
    assert match_key("Artist", "Track", "Extended Mix") != match_key(
        "Artist", "Track", "Radio Edit"
    )
    assert match_key(None, "Track", None) is None
    assert match_key("Artist", "", None) is None
