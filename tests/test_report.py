from __future__ import annotations

from conftest import row

from filmweb_ids import report
from filmweb_ids.build import build
from filmweb_ids.wdqs import Row


def test_lists_every_rejection_with_links() -> None:
    result = build(
        [
            row("Q200", "2001"),
            row("Q200", "2002"),
            row("Q100", "1000", movie="11", tv="22"),
            row("Q500", "5000", imdb="tt0000502"),
            row("Q500", "5000", imdb="tt0000501"),
            row("Q301", "3000", movie="44"),
            row("Q302", "3000", movie="45"),
            row("Q1", "1", imdb="tt0000009"),
            row("Q2", "2", imdb="tt0000009"),
            row("Q3", "3", tv="9"),
            row("Q4", "4", tv="9"),
            row("Q800", "8000", movie="abc"),
        ]
    )

    text = report.render(result, "Map updated.", report.Changes(1, 2, 3))

    assert "Map updated." in text
    assert "1 added, 2 removed, 3 changed" in text
    assert "#### Several Filmweb IDs on one item (P5032), the item is left out (1)" in text
    assert "- [Q200](https://www.wikidata.org/wiki/Q200): `2001`, `2002`" in text
    assert (
        "- [Q100](https://www.wikidata.org/wiki/Q100): "
        "[movie/11](https://www.themoviedb.org/movie/11), [tv/22](https://www.themoviedb.org/tv/22)"
    ) in text
    assert (
        "- [Q500](https://www.wikidata.org/wiki/Q500): "
        "[tt0000501](https://www.imdb.com/title/tt0000501/), "
        "[tt0000502](https://www.imdb.com/title/tt0000502/)"
    ) in text
    assert "#### One Filmweb ID on several items (P5032), the items are left out (1)" in text
    assert (
        "- `3000`: [Q301](https://www.wikidata.org/wiki/Q301), "
        "[Q302](https://www.wikidata.org/wiki/Q302)"
    ) in text
    assert (
        "- [tt0000009](https://www.imdb.com/title/tt0000009/): "
        "[Q1](https://www.wikidata.org/wiki/Q1), [Q2](https://www.wikidata.org/wiki/Q2)"
    ) in text
    assert (
        "- [tv/9](https://www.themoviedb.org/tv/9): "
        "[Q3](https://www.wikidata.org/wiki/Q3), [Q4](https://www.wikidata.org/wiki/Q4)"
    ) in text
    assert "- [Q800](https://www.wikidata.org/wiki/Q800) P4947: `abc`" in text
    assert "Titles with neither TMDB nor IMDb (" in text
    assert "- `8000`: [Q800](https://www.wikidata.org/wiki/Q800)" in text


def test_clean_run_says_nothing_was_rejected() -> None:
    text = report.render(build([row("Q1", "1", movie="2")]), "Map updated.", None)

    assert "Nothing was rejected." in text
    assert "<details>" not in text
    assert "added" not in text


def test_values_cannot_break_out_of_code_spans() -> None:
    uri = "http://www.wikidata.org/entity/P1"
    rows = [row("Q1", "x`y\n|z"), Row(uri, "1", "", "", "", "")]

    text = report.render(build(rows), "", None)

    assert "P5032: `x'y |z`" in text
    assert f"`{uri}` item: `{uri}`" in text


def test_long_lists_are_cut() -> None:
    rows = [row(f"Q{n}", "bad") for n in range(1, report.MAX_LIST_ITEMS + 11)]

    text = report.render(build(rows), "", None)

    assert f"Values in a wrong format, ignored ({report.MAX_LIST_ITEMS + 10})" in text
    assert "- … and 10 more" in text
    assert text.count("P5032: `bad`") == report.MAX_LIST_ITEMS


def test_fixes_list_is_complete_and_has_no_run_details() -> None:
    rows = [row(f"Q{n}", "bad") for n in range(1, report.MAX_LIST_ITEMS + 11)]

    text = report.render_fixes(build(rows))

    assert text.startswith("# Wikidata fixes\n")
    assert "## Values in a wrong format, ignored" in text
    assert text.count("P5032: `bad`") == report.MAX_LIST_ITEMS + 10
    assert "more" not in text
    assert "Map updated" not in text


def test_fixes_list_without_problems() -> None:
    text = report.render_fixes(build([row("Q1", "1", movie="2")]))

    assert "Nothing was rejected." in text


def test_items_covering_several_works_are_listed_apart_from_the_fixes() -> None:
    result = build(
        [
            row("Q1100", "11001", movie="551", several="http://www.wikidata.org/entity/Q127402430"),
            row("Q1100", "11002", movie="552", several="http://www.wikidata.org/entity/Q127402430"),
        ]
    )

    text = report.render_fixes(result)

    assert "Nothing was rejected." in text
    assert "Several Filmweb IDs" not in text
    assert "<summary>Items covering several works, not mapped (1)</summary>" in text
    assert (
        "- [Q1100](https://www.wikidata.org/wiki/Q1100): Filmweb `11001`, `11002`; "
        "TMDB [movie/551](https://www.themoviedb.org/movie/551), "
        "[movie/552](https://www.themoviedb.org/movie/552)"
    ) in text


def test_movie_and_tv_series_get_their_own_open_section() -> None:
    result = build([row("Q100", "1000", movie="11", tv="22", imdb="tt0000100")])

    text = report.render_fixes(result)

    assert "Nothing was rejected." in text
    assert "## One TMDB movie ID and one TMDB TV series ID on one item, `tmdb` is null (1)" in text
    assert "<details>" not in text
    assert (
        "- [Q100](https://www.wikidata.org/wiki/Q100): "
        "[movie/11](https://www.themoviedb.org/movie/11), [tv/22](https://www.themoviedb.org/tv/22)"
    ) in text


def test_new_issues_lists_what_the_previous_run_did_not_have() -> None:
    previous = {
        "issues": {
            "multipleValues": [],
            "movieAndTv": [{"wikidata": "Q100", "field": "tmdb", "values": ["movie/11", "tv/22"]}],
        }
    }
    current = {
        "issues": {
            "multipleValues": [
                {"wikidata": "Q200", "field": "filmweb", "values": ["2001", "2002"]}
            ],
            "sharedValues": [{"field": "imdb", "value": "tt0000009", "wikidata": ["Q1", "Q2"]}],
            "invalidValues": [{"wikidata": "Q800", "property": "P4947", "value": "abc"}],
            "movieAndTv": [
                {"wikidata": "Q100", "field": "tmdb", "values": ["movie/11", "tv/22"]},
                {"wikidata": "Q101", "field": "tmdb", "values": ["movie/12", "tv/23"]},
            ],
            "severalWorks": [],
        }
    }

    assert report.new_issues(previous, current) == [
        "to fix: [Q200](https://www.wikidata.org/wiki/Q200): Filmweb `2001`, `2002`",
        "to fix: IMDb [tt0000009](https://www.imdb.com/title/tt0000009/): "
        "[Q1](https://www.wikidata.org/wiki/Q1), [Q2](https://www.wikidata.org/wiki/Q2)",
        "to fix: [Q800](https://www.wikidata.org/wiki/Q800) P4947: `abc`",
        "movie and TV series: [Q101](https://www.wikidata.org/wiki/Q101): TMDB "
        "[movie/12](https://www.themoviedb.org/movie/12), [tv/23](https://www.themoviedb.org/tv/23)",
    ]
    assert report.new_issues(None, current) is None


def test_summary_shows_new_issues_or_says_there_are_none() -> None:
    result = build([row("Q1", "1")])

    assert "### New since the last run (1)\n\n- to fix: x" in report.render(
        result, "", None, ["to fix: x"]
    )
    assert "### New since the last run (0)\n\nNothing new." in report.render(result, "", None, [])
    assert "New since the last run" not in report.render(result, "", None, None)
