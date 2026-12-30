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
