from __future__ import annotations

import json
from pathlib import Path

import pytest

from filmweb_ids import cli, wdqs

FIXTURE = Path(__file__).parent / "fixtures" / "wdqs.csv"


def test_build_from_saved_response(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "v1"

    code = cli.main(["build", "--out", str(out), "--input", str(FIXTURE)])

    assert code == cli.EXIT_OK
    titles = json.loads((out / "filmweb.json").read_text())["titles"]
    by_filmweb = {title["filmweb"]: title for title in titles}
    assert by_filmweb == {
        187: {
            "wikidata": "Q44578",
            "filmweb": 187,
            "imdb": "tt0120338",
            "tmdb": {"type": "movie", "id": 597},
        },
        1000: {"wikidata": "Q100", "filmweb": 1000, "imdb": "tt0000100", "tmdb": None},
        4000: {"wikidata": "Q400", "filmweb": 4000, "imdb": "tt0000400", "tmdb": None},
        5000: {
            "wikidata": "Q500",
            "filmweb": 5000,
            "imdb": None,
            "tmdb": {"type": "movie", "id": 66},
        },
        6000: {"wikidata": "Q600", "filmweb": 6000, "imdb": None, "tmdb": None},
        7000: {"wikidata": "Q700", "filmweb": 7000, "imdb": "tt0000700", "tmdb": None},
        8000: {"wikidata": "Q800", "filmweb": 8000, "imdb": None, "tmdb": None},
    }
    assert list(by_filmweb) == sorted(by_filmweb)
    assert "## Filmweb ID map" in capsys.readouterr().out


def test_summary_goes_to_github_step_summary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))

    cli.main(["build", "--out", str(tmp_path / "v1"), "--input", str(FIXTURE)])

    assert "Map updated." in summary.read_text()
    assert capsys.readouterr().out == ""


def test_rejected_map_exits_with_an_error(tmp_path: Path) -> None:
    empty = tmp_path / "empty.csv"
    empty.write_text("item,fw,tm,tv,imdb,several\r\n")

    code = cli.main(["build", "--out", str(tmp_path / "v1"), "--input", str(empty)])

    assert code == cli.EXIT_REJECTED
    assert not (tmp_path / "v1").exists()


def test_failed_query_exits_with_an_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail() -> str:
        raise wdqs.WdqsError("HTTP 403: forbidden")

    monkeypatch.setattr(wdqs, "fetch", fail)

    code = cli.main(["build", "--out", str(tmp_path / "v1")])

    assert code == cli.EXIT_FAILED


def test_query_response_can_be_saved(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(wdqs, "fetch", lambda: FIXTURE.read_text())
    saved = tmp_path / "response.csv"

    code = cli.main(["build", "--out", str(tmp_path / "v1"), "--save-response", str(saved)])

    assert code == cli.EXIT_OK
    assert saved.read_text() == FIXTURE.read_text()


@pytest.mark.parametrize("value", ["-0.1", "1.5", "x"])
def test_max_drop_must_be_a_fraction(value: str) -> None:
    with pytest.raises(SystemExit):
        cli.main(["build", "--out", "v1", "--max-drop", value])


def test_fixes_list_is_written_when_asked(tmp_path: Path) -> None:
    fixes = tmp_path / "WIKIDATA-FIXES.md"

    code = cli.main(
        ["build", "--out", str(tmp_path / "v1"), "--input", str(FIXTURE), "--fixes", str(fixes)]
    )

    assert code == cli.EXIT_OK
    assert "[Q301](https://www.wikidata.org/wiki/Q301)" in fixes.read_text()


def test_readme_without_markers_fails_before_querying(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail() -> str:
        raise AssertionError("must not query Wikidata")

    monkeypatch.setattr(wdqs, "fetch", fail)
    readme = tmp_path / "README.md"
    readme.write_text("# filmweb-ids\n")

    code = cli.main(["build", "--out", str(tmp_path / "v1"), "--readme", str(readme)])

    assert code == cli.EXIT_FAILED


def test_readme_line_is_filled_in(tmp_path: Path) -> None:
    readme = tmp_path / "README.md"
    readme.write_text("# filmweb-ids\n\n<!-- last-update:start -->\n<!-- last-update:end -->\n")

    cli.main(
        ["build", "--out", str(tmp_path / "v1"), "--input", str(FIXTURE), "--readme", str(readme)]
    )

    assert "UTC, 7 titles" in readme.read_text()
