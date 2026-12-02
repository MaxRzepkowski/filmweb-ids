from __future__ import annotations

from conftest import row

from filmweb_ids.build import (
    InvalidValue,
    Issues,
    MultipleValues,
    SharedValue,
    Title,
    TmdbRef,
    build,
)
from filmweb_ids.wdqs import Row

TITANIC = Title("Q44578", 187, "tt0120338", TmdbRef("movie", 597))
FILM_IN_TWO_PARTS = "http://www.wikidata.org/entity/Q127402430"
CONFLATION = "http://www.wikidata.org/entity/Q14946528"


def test_item_with_one_id_of_each_kind() -> None:
    result = build([row("Q44578", "187", movie="597", imdb="tt0120338")])

    assert result.titles == (TITANIC,)
    assert result.issues == Issues()


def test_tv_series() -> None:
    result = build([row("Q20922", "31453", tv="1992", imdb="tt0069637")])

    assert result.titles == (Title("Q20922", 31453, "tt0069637", TmdbRef("tv", 1992)),)


def test_item_without_tmdb_or_imdb_is_kept_with_nulls() -> None:
    result = build([row("Q600", "6000")])

    assert result.titles == (Title("Q600", 6000, None, None),)
    assert result.issues == Issues()


def test_item_with_imdb_only() -> None:
    result = build([row("Q700", "7000", imdb="tt0000700")])

    assert result.titles == (Title("Q700", 7000, "tt0000700", None),)


def test_several_filmweb_ids_on_one_item_leave_the_item_out() -> None:
    result = build(
        [
            row("Q200", "2002", movie="33", imdb="tt0000200"),
            row("Q200", "2001", movie="33", imdb="tt0000200"),
            row("Q1", "1"),
        ]
    )

    assert [title.wikidata for title in result.titles] == ["Q1"]
    assert result.issues.multiple_values == (MultipleValues("Q200", "filmweb", ("2001", "2002")),)


def test_several_imdb_ids_on_one_item_give_null() -> None:
    result = build(
        [
            row("Q500", "5000", movie="66", imdb="tt0000502"),
            row("Q500", "5000", movie="66", imdb="tt0000501"),
        ]
    )

    assert result.titles == (Title("Q500", 5000, None, TmdbRef("movie", 66)),)
    assert result.issues.multiple_values == (
        MultipleValues("Q500", "imdb", ("tt0000501", "tt0000502")),
    )


def test_several_tmdb_movie_ids_on_one_item_give_null() -> None:
    result = build([row("Q400", "4000", movie="56"), row("Q400", "4000", movie="55")])

    assert result.titles == (Title("Q400", 4000, None, None),)
    assert result.issues.multiple_values == (
        MultipleValues("Q400", "tmdb", ("movie/55", "movie/56")),
    )


def test_one_tmdb_movie_and_one_tv_series_give_null_and_are_listed_apart() -> None:
    result = build([row("Q100", "1000", movie="11", tv="22", imdb="tt0000100")])

    assert result.titles == (Title("Q100", 1000, "tt0000100", None),)
    assert result.issues.multiple_values == ()
    assert result.issues.movie_and_tv == (MultipleValues("Q100", "tmdb", ("movie/11", "tv/22")),)


def test_more_tmdb_ids_than_one_movie_and_one_tv_series_are_a_fix() -> None:
    result = build(
        [
            row("Q101", "1010", movie="11", tv="22"),
            row("Q101", "1010", movie="12", tv="22"),
        ]
    )

    assert result.issues.movie_and_tv == ()
    assert result.issues.multiple_values == (
        MultipleValues("Q101", "tmdb", ("movie/11", "movie/12", "tv/22")),
    )


def test_movie_and_tv_series_on_several_works_stay_with_several_works() -> None:
    result = build(
        [
            row("Q102", "1020", movie="11", several=CONFLATION),
            row("Q102", "1020", tv="22", several=CONFLATION),
        ]
    )

    assert result.issues.movie_and_tv == ()
    assert result.issues.several_works == (MultipleValues("Q102", "tmdb", ("movie/11", "tv/22")),)


def test_filmweb_id_on_several_items_leaves_the_items_out() -> None:
    result = build(
        [
            row("Q302", "3000", movie="45"),
            row("Q301", "3000", movie="44"),
            row("Q10", "3001", movie="46"),
        ]
    )

    assert [title.filmweb for title in result.titles] == [3001]
    assert result.issues.shared_values == (SharedValue("filmweb", "3000", ("Q301", "Q302")),)


def test_imdb_id_on_several_items_is_left_out_of_all() -> None:
    result = build([row("Q2", "2", imdb="tt0000001"), row("Q1", "1", imdb="tt0000001")])

    assert result.titles == (Title("Q1", 1, None, None), Title("Q2", 2, None, None))
    assert result.issues.shared_values == (SharedValue("imdb", "tt0000001", ("Q1", "Q2")),)


def test_tmdb_id_on_several_items_is_left_out_of_all() -> None:
    result = build(
        [
            row("Q8870066", "7834", movie="66560", imdb="tt0000002"),
            row("Q2524411", "6564", movie="66560", imdb="tt0000001"),
        ]
    )

    assert result.titles == (
        Title("Q2524411", 6564, "tt0000001", None),
        Title("Q8870066", 7834, "tt0000002", None),
    )
    assert result.issues.shared_values == (
        SharedValue("tmdb", "movie/66560", ("Q2524411", "Q8870066")),
    )


def test_same_number_as_movie_and_as_series_is_not_shared() -> None:
    result = build([row("Q1", "1", movie="5"), row("Q2", "2", tv="5")])

    assert [title.tmdb for title in result.titles] == [TmdbRef("movie", 5), TmdbRef("tv", 5)]
    assert result.issues == Issues()


def test_left_out_item_does_not_take_ids_from_others() -> None:
    result = build(
        [
            row("Q1", "1", movie="5", imdb="tt0000001"),
            row("Q2", "2", movie="5", imdb="tt0000001"),
            row("Q2", "3", movie="5", imdb="tt0000001"),
        ]
    )

    assert result.titles == (Title("Q1", 1, "tt0000001", TmdbRef("movie", 5)),)
    assert result.issues.shared_values == ()


def test_every_id_appears_at_most_once() -> None:
    rows = [
        row(f"Q{n}", str(n % 7 + 1), movie=str(n % 5 + 1), imdb=f"tt{n % 3:07d}")
        for n in range(1, 40)
    ]

    titles = build(rows).titles

    for values in (
        [title.wikidata for title in titles],
        [title.filmweb for title in titles],
        [title.imdb for title in titles if title.imdb],
        [title.tmdb for title in titles if title.tmdb],
    ):
        assert len(values) == len(set(values))


def test_malformed_values_are_ignored_and_reported() -> None:
    result = build(
        [
            row("Q800", "8000", movie="abc", tv="012", imdb="nm0000001"),
            row("Q801", "film/Title-801"),
            row("Q802", "0"),
            row("Q803", "8003", imdb="tt123456"),
        ]
    )

    assert result.titles == (Title("Q800", 8000, None, None), Title("Q803", 8003, None, None))
    assert result.issues.invalid_values == (
        InvalidValue("Q800", "P345", "nm0000001"),
        InvalidValue("Q800", "P4947", "abc"),
        InvalidValue("Q800", "P4983", "012"),
        InvalidValue("Q801", "P5032", "film/Title-801"),
        InvalidValue("Q802", "P5032", "0"),
        InvalidValue("Q803", "P345", "tt123456"),
    )


def test_malformed_value_does_not_count_as_a_second_id() -> None:
    result = build([row("Q1", "1", movie="5"), row("Q1", "1", movie="x5")])

    assert result.titles[0].tmdb == TmdbRef("movie", 5)
    assert result.issues.multiple_values == ()


def test_subject_that_is_not_an_item_is_reported() -> None:
    uri = "http://www.wikidata.org/entity/P123"
    result = build([Row(uri, "1", "", "", "", "")])

    assert result.titles == ()
    assert result.issues.invalid_values == (InvalidValue(uri, "item", uri),)


def test_order_does_not_depend_on_row_order() -> None:
    rows = [
        row("Q10", "30", movie="1"),
        row("Q2", "100", movie="2"),
        row("Q10", "30", movie="3"),
        row("Q2", "100", movie="4"),
        row("Q9", "5"),
        row("Q3", "6", imdb="tt0000010"),
        row("Q4", "7", imdb="tt0000010"),
    ]

    forward = build(rows)
    backward = build(list(reversed(rows)))

    assert [title.filmweb for title in forward.titles] == [5, 6, 7, 30, 100]
    assert forward == backward
    assert [issue.item for issue in forward.issues.multiple_values] == ["Q2", "Q10"]


def test_duplicate_rows_change_nothing() -> None:
    rows = [row("Q1", "1", movie="5", imdb="tt0000001")]

    assert build(rows * 3) == build(rows)


def test_film_in_two_parts_keeps_its_several_ids_out_of_the_fixes() -> None:
    result = build(
        [
            row("Q1100", "11001", movie="551", imdb="tt0001100", several=FILM_IN_TWO_PARTS),
            row("Q1100", "11002", movie="552", imdb="tt0001100", several=FILM_IN_TWO_PARTS),
        ]
    )

    assert result.titles == ()
    assert result.issues.multiple_values == ()
    assert result.issues.several_works == (
        MultipleValues("Q1100", "filmweb", ("11001", "11002")),
        MultipleValues("Q1100", "tmdb", ("movie/551", "movie/552")),
    )


def test_film_in_two_parts_with_one_filmweb_id_is_mapped_without_the_parts_tmdb() -> None:
    result = build(
        [
            row("Q1200", "12000", movie="561", several=FILM_IN_TWO_PARTS),
            row("Q1200", "12000", movie="562", several=FILM_IN_TWO_PARTS),
        ]
    )

    assert result.titles == (Title("Q1200", 12000, None, None),)
    assert result.issues.several_works == (
        MultipleValues("Q1200", "tmdb", ("movie/561", "movie/562")),
    )
    assert result.issues.multiple_values == ()


def test_several_works_still_report_ids_shared_with_other_items() -> None:
    result = build(
        [
            row("Q1300", "13000", imdb="tt0001300", several=FILM_IN_TWO_PARTS),
            row("Q1301", "13001", imdb="tt0001300"),
        ]
    )

    assert result.issues.shared_values == (SharedValue("imdb", "tt0001300", ("Q1300", "Q1301")),)
    assert result.issues.several_works == ()


def test_conflation_of_language_versions_is_listed_apart() -> None:
    result = build(
        [
            row("Q1400", "14000", movie="571", imdb="tt0001401", several=CONFLATION),
            row("Q1400", "14000", movie="571", imdb="tt0001402", several=CONFLATION),
        ]
    )

    assert result.titles == (Title("Q1400", 14000, None, TmdbRef("movie", 571)),)
    assert result.issues.multiple_values == ()
    assert result.issues.several_works == (
        MultipleValues("Q1400", "imdb", ("tt0001401", "tt0001402")),
    )


def test_item_in_two_such_classes_gives_repeated_rows_that_count_once() -> None:
    result = build(
        [
            row("Q1500", "15000", imdb="tt0001500", several=CONFLATION),
            row("Q1500", "15000", imdb="tt0001500", several=FILM_IN_TWO_PARTS),
        ]
    )

    assert result.titles == (Title("Q1500", 15000, "tt0001500", None),)
    assert result.issues == Issues()


def test_same_tmdb_number_as_movie_and_tv_is_a_fix_even_on_several_works() -> None:
    result = build(
        [
            row("Q1600", "16000", movie="29266", several=CONFLATION),
            row("Q1600", "16000", tv="29266", several=CONFLATION),
        ]
    )

    assert result.titles == (Title("Q1600", 16000, None, None),)
    assert result.issues.multiple_values == (
        MultipleValues("Q1600", "tmdb", ("movie/29266", "tv/29266")),
    )
    assert result.issues.several_works == ()
