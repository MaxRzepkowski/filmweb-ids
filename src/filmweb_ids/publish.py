"""Build the map from WDQS rows and replace the published files when it is safe and needed."""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from filmweb_ids import guard, readme, report
from filmweb_ids.build import build
from filmweb_ids.output import (
    MAPPING_FILE,
    META_FILE,
    SCHEMA_FILE,
    meta_content,
    meta_without_date,
    render_mapping,
    render_meta,
    schema_text,
    write_atomic,
)
from filmweb_ids.wdqs import Row


@dataclass(frozen=True, slots=True)
class Outcome:
    status: Literal["updated", "unchanged", "rejected"]
    report: str
    """Markdown summary of the run."""


def publish(
    rows: Iterable[Row],
    out_dir: Path,
    *,
    now: datetime,
    max_drop: float = guard.DEFAULT_MAX_DROP,
    fixes_path: Path | None = None,
    readme_path: Path | None = None,
) -> Outcome:
    """Build the map and write it to ``out_dir``, with the Wikidata fixes list at ``fixes_path``
    and the "last updated" line in the README at ``readme_path``.

    Nothing is written when the guard rejects the map, and nothing changes when Wikidata did not.
    """
    result = build(rows)
    mapping_text = render_mapping(result.titles)
    meta_path = out_dir / META_FILE
    meta = meta_content(result)

    previous_text = _read(out_dir / MAPPING_FILE)
    changes = _changes(previous_text, mapping_text)
    previous_meta_text = _read(meta_path)
    previous_meta = None if previous_meta_text is None else meta_without_date(previous_meta_text)
    new = report.new_issues(previous_meta, meta)

    try:
        guard.check(mapping_text, previous_text, max_drop)
    except guard.GuardError as error:
        problems = "\n".join(f"- {problem}" for problem in error.problems)
        status = f"**Not published.** The published map stays as it was:\n\n{problems}"
        return Outcome("rejected", report.render(result, status, changes, new))

    files = {out_dir / SCHEMA_FILE: schema_text(), out_dir / MAPPING_FILE: mapping_text}
    if fixes_path is not None:
        files[fixes_path] = report.render_fixes(result)
    unchanged = all(_read(path) == text for path, text in files.items()) and previous_meta == meta
    if unchanged:
        outcome = Outcome(
            "unchanged", report.render(result, "No changes in Wikidata.", changes, new)
        )
    else:
        for path, text in files.items():
            write_atomic(path, text)
        write_atomic(meta_path, render_meta(meta, _utc(now)))
        outcome = Outcome("updated", report.render(result, "Map updated.", changes, new))

    if readme_path is not None:
        readme.refresh(readme_path, meta_path)
    return outcome


def _utc(moment: datetime) -> str:
    if moment.tzinfo is None:
        raise ValueError("timestamp must be timezone-aware")
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None


def _changes(previous_text: str | None, mapping_text: str) -> report.Changes | None:
    if previous_text is None:
        return None
    previous = _titles(previous_text)
    current = _titles(mapping_text)
    if previous is None or current is None:
        return None
    return report.Changes(
        added=len(current.keys() - previous.keys()),
        removed=len(previous.keys() - current.keys()),
        changed=sum(1 for key in current.keys() & previous.keys() if current[key] != previous[key]),
    )


def _titles(text: str) -> dict[Any, Any] | None:
    """Records of a map by Filmweb ID; None if the map is unreadable."""
    try:
        document = json.loads(text)
    except json.JSONDecodeError:
        return None
    titles = document.get("titles") if isinstance(document, dict) else None
    if not isinstance(titles, list):
        return None
    return {title.get("filmweb"): title for title in titles if isinstance(title, dict)}
