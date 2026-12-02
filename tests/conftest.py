from __future__ import annotations

from pathlib import Path

import pytest

from filmweb_ids.wdqs import Row

FIXTURES = Path(__file__).parent / "fixtures"
ENTITY = "http://www.wikidata.org/entity/"


def row(
    qid: str, filmweb: str, movie: str = "", tv: str = "", imdb: str = "", several: str = ""
) -> Row:
    """A WDQS row for item ``qid``; empty strings stand for unbound values."""
    return Row(ENTITY + qid, filmweb, movie, tv, imdb, several)


@pytest.fixture
def wdqs_csv() -> str:
    return (FIXTURES / "wdqs.csv").read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def _no_step_summary(monkeypatch: pytest.MonkeyPatch) -> None:
    # Tests run inside GitHub Actions too; they must not write to the real job summary.
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
