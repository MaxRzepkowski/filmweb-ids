from __future__ import annotations

import json
from pathlib import Path

import pytest

from filmweb_ids.build import (
    BuildResult,
    InvalidValue,
    Issues,
    MultipleValues,
    SharedValue,
    Title,
    TmdbRef,
)
from filmweb_ids.output import (
    meta_content,
    meta_without_date,
    render_mapping,
    render_meta,
    stats,
    write_atomic,
)

TITANIC = Title("Q44578", 187, "tt0120338", TmdbRef("movie", 597))
SERIES = Title("Q20922", 31453, "tt0069637", TmdbRef("tv", 1992))
BARE = Title("Q600", 6000, None, None)


def test_mapping_has_one_record_per_line() -> None:
    text = render_mapping((TITANIC, BARE, SERIES))

    assert text == (
        "{\n"
        '  "schemaVersion": 1,\n'
        '  "source": "Wikidata",\n'
        '  "license": "CC0-1.0",\n'
        '  "titles": [\n'
        '    {"wikidata": "Q44578", "filmweb": 187, "imdb": "tt0120338", '
        '"tmdb": {"type": "movie", "id": 597}},\n'
        '    {"wikidata": "Q600", "filmweb": 6000, "imdb": null, "tmdb": null},\n'
        '    {"wikidata": "Q20922", "filmweb": 31453, "imdb": "tt0069637", '
        '"tmdb": {"type": "tv", "id": 1992}}\n'
        "  ]\n"
        "}\n"
    )


def test_every_direction_is_one_lookup_away() -> None:
    titles = json.loads(render_mapping((TITANIC, BARE, SERIES)))["titles"]

    by_filmweb = {title["filmweb"]: title for title in titles}
    by_wikidata = {title["wikidata"]: title for title in titles}
    by_imdb = {title["imdb"]: title for title in titles if title["imdb"]}
    by_tmdb = {
        f"{title['tmdb']['type']}/{title['tmdb']['id']}": title for title in titles if title["tmdb"]
    }

    assert by_filmweb[187]["tmdb"] == {"type": "movie", "id": 597}
    assert by_wikidata["Q20922"]["filmweb"] == 31453
    assert by_imdb["tt0120338"]["wikidata"] == "Q44578"
    assert by_tmdb["tv/1992"]["filmweb"] == 31453


def test_empty_mapping_is_valid_json() -> None:
    assert json.loads(render_mapping(()))["titles"] == []


def test_same_input_gives_the_same_bytes() -> None:
    assert render_mapping((TITANIC, SERIES)).encode() == render_mapping((TITANIC, SERIES)).encode()


def test_stats() -> None:
    imdb_only = Title("Q700", 7000, "tt0000700", None)

    counts = stats((TITANIC, SERIES, imdb_only, BARE, Title("Q601", 6001, None, None)))

    assert counts.titles == 5
    assert counts.with_tmdb == 2
    assert counts.with_tmdb_movie == 1
    assert counts.with_tmdb_tv == 1
    assert counts.with_imdb_only == 1
    assert counts.without_tmdb_or_imdb == 2


def test_meta_puts_the_date_second_and_round_trips_without_it() -> None:
    result = BuildResult(
        titles=(TITANIC,),
        issues=Issues(
            multiple_values=(MultipleValues("Q100", "tmdb", ("movie/11", "movie/12")),),
            shared_values=(SharedValue("imdb", "tt0000001", ("Q1", "Q2")),),
            invalid_values=(InvalidValue("Q800", "P4947", "abc"),),
        ),
    )
    content = meta_content(result)

    text = render_meta(content, "2026-12-07T03:17:00Z")
    document = json.loads(text)

    assert list(document)[:2] == ["schemaVersion", "generatedAt"]
    assert document["counts"]["titles"] == 1
    assert document["issues"] == {
        "multipleValues": [
            {"wikidata": "Q100", "field": "tmdb", "values": ["movie/11", "movie/12"]}
        ],
        "sharedValues": [{"field": "imdb", "value": "tt0000001", "wikidata": ["Q1", "Q2"]}],
        "invalidValues": [{"wikidata": "Q800", "property": "P4947", "value": "abc"}],
        "severalWorks": [],
        "movieAndTv": [],
    }
    assert meta_without_date(text) == content


@pytest.mark.parametrize("text", ["", "[]", "{"])
def test_unreadable_meta_compares_as_none(text: str) -> None:
    assert meta_without_date(text) is None


def test_write_atomic_replaces_the_file_and_leaves_no_temporary(tmp_path: Path) -> None:
    target = tmp_path / "v1" / "filmweb.json"

    write_atomic(target, "first\n")
    write_atomic(target, "second\n")

    assert target.read_bytes() == b"second\n"
    assert [path.name for path in target.parent.iterdir()] == ["filmweb.json"]


def test_write_atomic_makes_the_file_readable_by_everyone(tmp_path: Path) -> None:
    target = tmp_path / "meta.json"

    write_atomic(target, "{}\n")

    assert target.stat().st_mode & 0o777 == 0o644
