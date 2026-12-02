"""Refuse to publish a map that is clearly worse than the one consumers already have.

Consumers fetch the published file unattended, so a broken run must fail loudly and leave the
last good version in place rather than overwrite it with an empty or truncated map.
"""

from __future__ import annotations

import json
from typing import Any

# A day of Wikidata edits moves the count by a fraction of a percent; a larger drop points
# at a broken query or a partial response.
DEFAULT_MAX_DROP = 0.10


class GuardError(Exception):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


def check(mapping_text: str, previous_text: str | None, max_drop: float = DEFAULT_MAX_DROP) -> None:
    """Raise ``GuardError`` unless ``mapping_text`` may replace ``previous_text``."""
    try:
        document = json.loads(mapping_text)
    except json.JSONDecodeError as error:
        raise GuardError([f"output is not valid JSON: {error}"]) from error

    count = len(document["titles"])
    if count == 0:
        raise GuardError(["output has no titles"])
    repeated = _repeated_ids(document["titles"])
    if repeated:
        raise GuardError(["an ID appears in more than one record", *repeated])

    if previous_text is None:
        return
    previous = _title_count(previous_text)
    if previous is None:
        raise GuardError(["published map is unreadable; fix or remove it before publishing"])
    if previous and count < previous * (1 - max_drop):
        raise GuardError(
            [
                f"titles dropped from {previous} to {count} "
                f"({(previous - count) / previous:.1%}), more than the {max_drop:.0%} limit"
            ]
        )


def _title_count(text: str) -> int | None:
    try:
        document: Any = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(document, dict) or not isinstance(document.get("titles"), list):
        return None
    return len(document["titles"])


def _repeated_ids(titles: list[dict[str, Any]], limit: int = 20) -> list[str]:
    """IDs held by several records; consumers rely on every lookup finding at most one."""
    problems = []
    for name in ("wikidata", "filmweb", "imdb", "tmdb"):
        seen: set[str] = set()
        for title in titles:
            value = title[name]
            if value is None:
                continue
            key = json.dumps(value, sort_keys=True)
            if key in seen:
                problems.append(f"{name} {key}")
            seen.add(key)
    return problems[:limit]
