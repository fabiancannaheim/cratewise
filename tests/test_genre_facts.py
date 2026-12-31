"""What is commonly known about genres (D-132)."""

from __future__ import annotations

import pytest

from cratewise.core import genre_facts as facts


@pytest.mark.parametrize(
    ("child", "parent"),
    [("House", "Electronic"), ("Organic House", "House"), ("Organic House", "Electronic"),
     ("Boom Bap", "Hip-Hop"), ("Minimal Techno", "Techno")],
)  # fmt: skip
def test_what_everybody_agrees_on(child: str, parent: str) -> None:
    assert facts.is_kind_of(child, parent)
    assert not facts.is_kind_of(parent, child)


def test_no_genre_is_a_kind_of_itself_through_others() -> None:
    def above(name: str, path: tuple[str, ...]) -> None:
        assert name not in path, path
        for p in facts.wider(name):
            above(p, (*path, name))

    for name in facts.names():
        above(name, ())


@pytest.mark.parametrize(
    ("raw", "name"),
    [("hip hop", "Hip-Hop"), ("Conscious Hip-Hop/Rap", "Conscious Hip-Hop"),
     ("General Hip Hop", "Hip-Hop")],
)  # fmt: skip
def test_spellings_and_names_with_more_to_them(raw: str, name: str) -> None:
    assert (facts.written(raw) or facts.part_of(raw)) == name


def test_words_that_are_no_genre() -> None:
    assert facts.no_genre("Instrumental")
    assert not facts.no_genre("House")
    assert facts.written("Pacific Zzyzx") is None and facts.part_of("Pacific Zzyzx") is None


@pytest.mark.parametrize(
    ("raw", "mothers"),
    [("Deep House", {"House"}), ("House", {"House"}), ("Electronic", set()),
     ("Melodic House & Techno", {"House", "Techno"}), ("Jungle", {"Drum & Bass"}),
     ("Boom Bap", {"Hip-Hop"}), ("Grunge", {"Rock"}), ("Thrash Metal", {"Metal"}),
     ("Hard Bop", {"Jazz"}), ("Bossa Nova", {"Brazilian"}), ("Bachata", {"Latin"}),
     ("Rocksteady", {"Reggae & Dub"}), ("Bluegrass", {"Country"}), ("Baroque", {"Classical"}),
     ("Viking Metal", {"Metal"}), ("Crust Punk", {"Punk"}), ("Zzyzx Core", set())],
)  # fmt: skip
def test_every_kind_of_music_has_its_mother_genre(raw: str, mothers: set[str]) -> None:
    """The last ones are only in the file from Wikidata."""
    assert set(facts.mothers(raw)) == mothers


def test_the_lists_hang_together() -> None:
    assert set(facts.MOTHERS) <= set(facts.names())
    lost = {n for n in facts.names() if not facts.mothers(n)}
    # Worlds above the mother genres, and a few that belong to none of them.
    assert lost == {
        "Electronic", "Rock & Indie", "Hip-Hop & R&B", "Funk, Soul & Disco", "World & Latin",
        "Folk & Country", "Classical & Soundtrack",
        "Indie Dance", "Dark Disco", "Eurodance", "Moombahton", "Balkan", "Fado", "Flamenco",
        "Polka",
    }  # fmt: skip
