from __future__ import annotations

import pytest

from filmweb_ids.build import Title, TmdbRef
from filmweb_ids.guard import GuardError, check
from filmweb_ids.output import render_mapping


def mapping(count: int) -> str:
    return render_mapping(
        tuple(Title(f"Q{n}", n, f"tt{n:07d}", TmdbRef("movie", n)) for n in range(1, count + 1))
    )


def test_first_publication_needs_only_a_valid_nonempty_map() -> None:
    check(mapping(1), None)


def test_empty_map_is_rejected() -> None:
    with pytest.raises(GuardError, match="no titles"):
        check(mapping(0), None)


def test_invalid_json_is_rejected() -> None:
    with pytest.raises(GuardError, match="not valid JSON"):
        check("{", None)


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        ('"Q2"', '"Q1"', 'wikidata "Q1"'),
        ('"filmweb": 2', '"filmweb": 1', "filmweb 1"),
        ('"tt0000002"', '"tt0000001"', 'imdb "tt0000001"'),
        ('"id": 2}', '"id": 1}', 'tmdb {"id": 1, "type": "movie"}'),
    ],
)
def test_an_id_in_two_records_is_rejected(old: str, new: str, problem: str) -> None:
    text = mapping(2).replace(old, new)

    with pytest.raises(GuardError, match="more than one record") as error:
        check(text, None)
    assert problem in error.value.problems


def test_drop_within_the_limit_is_accepted() -> None:
    check(mapping(90), mapping(100), max_drop=0.10)


def test_drop_beyond_the_limit_is_rejected() -> None:
    with pytest.raises(GuardError, match=r"from 100 to 89 \(11\.0%\)"):
        check(mapping(89), mapping(100), max_drop=0.10)


def test_growth_is_accepted() -> None:
    check(mapping(200), mapping(100))


def test_unreadable_published_map_blocks_publication() -> None:
    with pytest.raises(GuardError, match="unreadable"):
        check(mapping(10), "not json")
