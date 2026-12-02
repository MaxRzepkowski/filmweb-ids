"""Keep the "last updated" line of the README in step with the published map.

The line is derived from ``meta.json`` alone, so it changes exactly when the map does and a day
without changes in Wikidata still produces no commit.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from filmweb_ids import REPO_URL
from filmweb_ids.output import write_atomic

START = "<!-- last-update:start -->"
END = "<!-- last-update:end -->"


class ReadmeError(Exception):
    """The README cannot take the line."""


def check(path: Path) -> None:
    """Fail early, before any query, when the README is missing its markers."""
    _split(path.read_text(encoding="utf-8"))


def status_line(generated_at: str, titles: int) -> str:
    moment = datetime.strptime(generated_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    return (
        f"Last updated on {moment:%Y-%m-%d} at {moment:%H:%M} UTC, {titles:,} titles "
        f"([history]({REPO_URL}/commits/main/v1/filmweb.json))."
    )


def with_status(readme: str, line: str) -> str:
    before, after = _split(readme)
    return f"{before}{START}\n{line}\n{END}{after}"


def refresh(path: Path, meta_path: Path) -> bool:
    """Rewrite the line from ``meta_path``; return whether the README changed."""
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    line = status_line(meta["generatedAt"], meta["counts"]["titles"])
    current = path.read_text(encoding="utf-8")
    updated = with_status(current, line)
    if updated == current:
        return False
    write_atomic(path, updated)
    return True


def _split(readme: str) -> tuple[str, str]:
    start = readme.find(START)
    end = readme.find(END, start + len(START))
    if start < 0 or end < 0:
        raise ReadmeError(f"the README needs the markers {START} and {END}")
    return readme[:start], readme[end + len(END) :]
