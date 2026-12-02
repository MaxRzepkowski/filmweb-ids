from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from conftest import row

from filmweb_ids.output import schema_text
from filmweb_ids.publish import publish
from filmweb_ids.wdqs import Row

FIRST_RUN = datetime(2026, 12, 7, 3, 17, 5, tzinfo=UTC)
NEXT_DAY = datetime(2026, 12, 8, 3, 17, 9, tzinfo=UTC)

ROWS = [
    row("Q44578", "187", movie="597", imdb="tt0120338"),
    row("Q20922", "31453", tv="1992", imdb="tt0069637"),
    row("Q600", "6000"),
]


def files(out: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in sorted(out.iterdir())}


def test_first_run_writes_map_meta_and_schema(tmp_path: Path) -> None:
    outcome = publish(ROWS, tmp_path, now=FIRST_RUN)

    assert outcome.status == "updated"
    assert sorted(files(tmp_path)) == ["filmweb.json", "filmweb.schema.json", "meta.json"]
    titles = json.loads((tmp_path / "filmweb.json").read_text())["titles"]
    assert titles[0] == {
        "wikidata": "Q44578",
        "filmweb": 187,
        "imdb": "tt0120338",
        "tmdb": {"type": "movie", "id": 597},
    }
    assert (tmp_path / "filmweb.schema.json").read_text() == schema_text()
    meta = json.loads((tmp_path / "meta.json").read_text())
    assert meta["generatedAt"] == "2026-12-07T03:17:05Z"
    assert meta["counts"]["titles"] == 3


def test_same_data_next_day_changes_no_byte(tmp_path: Path) -> None:
    publish(ROWS, tmp_path, now=FIRST_RUN)
    before = files(tmp_path)

    outcome = publish(list(reversed(ROWS)), tmp_path, now=NEXT_DAY)

    assert outcome.status == "unchanged"
    assert files(tmp_path) == before


def test_changed_data_rewrites_map_and_meta_date(tmp_path: Path) -> None:
    publish(ROWS, tmp_path, now=FIRST_RUN)

    outcome = publish([*ROWS, row("Q700", "7000", imdb="tt0000700")], tmp_path, now=NEXT_DAY)

    assert outcome.status == "updated"
    titles = json.loads((tmp_path / "filmweb.json").read_text())["titles"]
    assert 7000 in [title["filmweb"] for title in titles]
    assert json.loads((tmp_path / "meta.json").read_text())["generatedAt"] == "2026-12-08T03:17:09Z"
    assert "1 added, 0 removed, 0 changed" in outcome.report


def test_change_only_in_rejected_values_updates_meta(tmp_path: Path) -> None:
    publish(ROWS, tmp_path, now=FIRST_RUN)
    mapping_before = (tmp_path / "filmweb.json").read_bytes()

    outcome = publish([*ROWS, row("Q801", "film/x")], tmp_path, now=NEXT_DAY)

    assert outcome.status == "updated"
    assert (tmp_path / "filmweb.json").read_bytes() == mapping_before
    meta = json.loads((tmp_path / "meta.json").read_text())
    assert meta["issues"]["invalidValues"] == [
        {"wikidata": "Q801", "property": "P5032", "value": "film/x"}
    ]


def test_outdated_schema_copy_is_replaced(tmp_path: Path) -> None:
    publish(ROWS, tmp_path, now=FIRST_RUN)
    (tmp_path / "filmweb.schema.json").write_text("{}")

    outcome = publish(ROWS, tmp_path, now=NEXT_DAY)

    assert outcome.status == "updated"
    assert (tmp_path / "filmweb.schema.json").read_text() == schema_text()


def test_large_drop_keeps_the_published_files(tmp_path: Path) -> None:
    many = [row(f"Q{n}", str(n), movie=str(n)) for n in range(1, 101)]
    publish(many, tmp_path, now=FIRST_RUN)
    before = files(tmp_path)

    outcome = publish(many[:80], tmp_path, now=NEXT_DAY)

    assert outcome.status == "rejected"
    assert "Not published" in outcome.report
    assert "from 100 to 80" in outcome.report
    assert files(tmp_path) == before


@pytest.mark.parametrize("rows", [[], [row("Q1", "not-a-number")]], ids=["no rows", "no valid"])
def test_empty_result_is_rejected_and_nothing_written(tmp_path: Path, rows: list[Row]) -> None:
    outcome = publish(rows, tmp_path, now=FIRST_RUN)

    assert outcome.status == "rejected"
    assert not tmp_path.joinpath("filmweb.json").exists()


def test_naive_time_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        publish(ROWS, tmp_path, now=datetime(2026, 12, 7))  # noqa: DTZ001


def test_fixes_list_is_written_beside_the_map(tmp_path: Path) -> None:
    out, fixes = tmp_path / "v1", tmp_path / "WIKIDATA-FIXES.md"

    publish([*ROWS, row("Q801", "film/x")], out, now=FIRST_RUN, fixes_path=fixes)

    text = fixes.read_text()
    assert text.startswith("# Wikidata fixes\n")
    assert "[Q801](https://www.wikidata.org/wiki/Q801) P5032: `film/x`" in text


def test_fixes_list_is_stable_and_follows_changes(tmp_path: Path) -> None:
    out, fixes = tmp_path / "v1", tmp_path / "WIKIDATA-FIXES.md"
    publish(ROWS, out, now=FIRST_RUN, fixes_path=fixes)
    before = fixes.read_bytes()

    same = publish(ROWS, out, now=NEXT_DAY, fixes_path=fixes)
    assert same.status == "unchanged"
    assert fixes.read_bytes() == before

    fixes.unlink()
    restored = publish(ROWS, out, now=NEXT_DAY, fixes_path=fixes)
    assert restored.status == "updated"
    assert fixes.read_bytes() == before


def test_rejected_map_leaves_the_fixes_list_alone(tmp_path: Path) -> None:
    fixes = tmp_path / "WIKIDATA-FIXES.md"

    outcome = publish([], tmp_path / "v1", now=FIRST_RUN, fixes_path=fixes)

    assert outcome.status == "rejected"
    assert not fixes.exists()


def test_readme_date_follows_the_map_not_the_run(tmp_path: Path) -> None:
    out, readme = tmp_path / "v1", tmp_path / "README.md"
    readme.write_text("<!-- last-update:start -->\n<!-- last-update:end -->\n")

    publish(ROWS, out, now=FIRST_RUN, readme_path=readme)
    first = readme.read_text()
    assert "2026-12-07 at 03:17 UTC, 3 titles" in first

    publish(ROWS, out, now=NEXT_DAY, readme_path=readme)
    assert readme.read_text() == first

    publish([*ROWS, row("Q700", "7000")], out, now=NEXT_DAY, readme_path=readme)
    assert "2026-12-08 at 03:17 UTC, 4 titles" in readme.read_text()


def test_rejected_map_leaves_the_readme_alone(tmp_path: Path) -> None:
    readme = tmp_path / "README.md"
    readme.write_text("<!-- last-update:start -->\n<!-- last-update:end -->\n")

    publish([], tmp_path / "v1", now=FIRST_RUN, readme_path=readme)

    assert readme.read_text() == "<!-- last-update:start -->\n<!-- last-update:end -->\n"


def test_summary_lists_issues_new_since_the_previous_run(tmp_path: Path) -> None:
    first = publish(ROWS, tmp_path, now=FIRST_RUN)

    outcome = publish([*ROWS, row("Q100", "1000", movie="11", tv="22")], tmp_path, now=NEXT_DAY)

    assert "New since the last run" not in first.report
    assert "### New since the last run (1)" in outcome.report
    assert (
        "- movie and TV series: [Q100](https://www.wikidata.org/wiki/Q100): TMDB" in outcome.report
    )

    again = publish([*ROWS, row("Q100", "1000", movie="11", tv="22")], tmp_path, now=NEXT_DAY)

    assert again.status == "unchanged"
    assert "### New since the last run (0)\n\nNothing new." in again.report
