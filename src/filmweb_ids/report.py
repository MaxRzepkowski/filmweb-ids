"""Markdown reports: the summary of a run and the published list of Wikidata items to fix.

Every gap and error in the map is fixed in Wikidata, so both link each affected item and name
the property to look at.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from filmweb_ids.build import QID_RE, BuildResult, Field
from filmweb_ids.output import stats

LABELS: dict[Field, str] = {"filmweb": "Filmweb", "imdb": "IMDb", "tmdb": "TMDB"}
PROPERTIES: dict[Field, str] = {"filmweb": "P5032", "imdb": "P345", "tmdb": "P4947/P4983"}

# GitHub caps a step summary at 1 MiB; long lists are cut well before that.
MAX_LIST_ITEMS = 500

# Issue lists of meta.json, and how a new entry in each is introduced in the run summary.
ISSUE_LISTS = {
    "multipleValues": "to fix",
    "sharedValues": "to fix",
    "invalidValues": "to fix",
    "movieAndTv": "movie and TV series",
    "severalWorks": "several works",
}


@dataclass(frozen=True, slots=True)
class Changes:
    added: int
    removed: int
    changed: int


def render(
    result: BuildResult, status: str, changes: Changes | None, new: list[str] | None = None
) -> str:
    """The run summary; ``new`` lists the issues the previous run did not have, if it is known."""
    counts = stats(result.titles)
    lines = ["## Filmweb ID map", "", status, ""]

    lines += ["| | titles |", "|---|---:|"]
    lines += [
        f"| in the map | {counts.titles} |",
        f"| with TMDB | {counts.with_tmdb} |",
        f"| with TMDB movie | {counts.with_tmdb_movie} |",
        f"| with TMDB TV series | {counts.with_tmdb_tv} |",
        f"| with IMDb but no TMDB | {counts.with_imdb_only} |",
        f"| with neither TMDB nor IMDb | {counts.without_tmdb_or_imdb} |",
    ]
    if changes is not None:
        lines += [
            "",
            f"Against the published map: {changes.added} added, {changes.removed} removed, "
            f"{changes.changed} changed.",
        ]
    if new is not None:
        # Intended cases are not fixes, but a mistake can look like one; a new entry gets a look.
        lines += ["", f"### New since the last run ({len(new)})", ""]
        lines += _bullets(new, MAX_LIST_ITEMS) if new else ["Nothing new."]

    lines += ["", "### To fix in Wikidata", ""]
    lines += _fixes(result, heading="####", limit=MAX_LIST_ITEMS)
    return "\n".join(lines).rstrip("\n") + "\n"


def render_fixes(result: BuildResult) -> str:
    """The published list of Wikidata items to fix, without anything that changes per run."""
    lines = [
        "# Wikidata fixes",
        "",
        "Wikidata items the Filmweb ID map cannot use as they are. Fix them in Wikidata, not",
        "in this repository; the map and this list follow with the next daily run. The Wikidata",
        "Query Service can take a while to see a fresh edit.",
        "",
        *_fixes(result, heading="##", limit=None),
    ]
    return "\n".join(lines).rstrip("\n") + "\n"


def _fixes(result: BuildResult, *, heading: str, limit: int | None) -> list[str]:
    issues = result.issues
    lines: list[str] = []
    if not (issues.multiple_values or issues.shared_values or issues.invalid_values):
        lines += ["Nothing was rejected.", ""]

    def section(title: str, entries: list[str]) -> list[str]:
        if not entries:
            return []
        return [f"{heading} {title} ({len(entries)})", "", *_bullets(entries, limit), ""]

    consequence: dict[Field, str] = {
        "filmweb": "the item is left out",
        "imdb": "`imdb` is null",
        "tmdb": "`tmdb` is null",
    }
    for name in LABELS:
        lines += section(
            f"Several {LABELS[name]} IDs on one item ({PROPERTIES[name]}), {consequence[name]}",
            [
                f"{_link(issue.item)}: {', '.join(_value(name, value) for value in issue.values)}"
                for issue in issues.multiple_values
                if issue.field == name
            ],
        )
    for name in LABELS:
        lines += section(
            f"One {LABELS[name]} ID on several items ({PROPERTIES[name]}), "
            + ("the items are left out" if name == "filmweb" else "left out of all of them"),
            [
                f"{_value(name, issue.value)}: {', '.join(_link(item) for item in issue.items)}"
                for issue in issues.shared_values
                if issue.field == name
            ],
        )
    lines += section(
        "Values in a wrong format, ignored",
        [
            f"{_link(issue.item)} {issue.property}: `{_code(issue.value)}`"
            for issue in issues.invalid_values
        ],
    )

    movie_and_tv = [
        f"{_link(issue.item)}: {', '.join(_value('tmdb', value) for value in issue.values)}"
        for issue in issues.movie_and_tv
    ]
    if movie_and_tv:
        lines += [
            f"{heading} One TMDB movie ID and one TMDB TV series ID on one item, `tmdb` is null "
            f"({len(movie_and_tv)})",
            "",
            "TMDB often lists a TV film both as a movie and as a miniseries, and then both IDs are",
            "right. A wrong ID added to the item looks the same, so each one is worth one check.",
            "",
            *_bullets(movie_and_tv, limit),
            "",
        ]

    several: dict[str, list[str]] = {}
    for issue in issues.several_works:
        values = ", ".join(_value(issue.field, value) for value in issue.values)
        several.setdefault(issue.item, []).append(f"{LABELS[issue.field]} {values}")
    if several:
        lines += [
            "<details>",
            f"<summary>Items covering several works, not mapped ({len(several)})</summary>",
            "",
            "Wikidata keeps each of these as one item holding an ID for each work: a film in",
            "two parts (Q127402430), a conflation (Q14946528) such as language versions shot",
            "separately, or a film series (Q24856). They are intended, so there is nothing to fix.",
            "",
            *_bullets(
                [f"{_link(item)}: {'; '.join(text)}" for item, text in several.items()], limit
            ),
            "",
            "</details>",
            "",
        ]

    without = [
        f"`{title.filmweb}`: {_link(title.wikidata)}"
        for title in result.titles
        if title.tmdb is None and title.imdb is None
    ]
    if without:
        lines += [
            "<details>",
            f"<summary>Titles with neither TMDB nor IMDb ({len(without)})</summary>",
            "",
            *_bullets(without, limit),
            "",
            "</details>",
            "",
        ]
    return lines


def new_issues(previous: Mapping[str, Any] | None, current: Mapping[str, Any]) -> list[str] | None:
    """Entries of the issue lists in ``meta.json`` that ``previous`` does not have; None without
    a previous ``meta.json`` to compare with."""
    if previous is None or not isinstance(previous.get("issues"), dict):
        return None
    lines = []
    for key, kind in ISSUE_LISTS.items():
        before = previous["issues"].get(key)
        seen = {_key(entry) for entry in before} if isinstance(before, list) else set()
        lines += [
            f"{kind}: {_describe(entry)}"
            for entry in current["issues"][key]
            if _key(entry) not in seen
        ]
    return lines


def _key(entry: object) -> str:
    return json.dumps(entry, sort_keys=True, ensure_ascii=False)


def _describe(entry: Mapping[str, Any]) -> str:
    """One entry of a ``meta.json`` issue list as a report line."""
    if "property" in entry:
        return f"{_link(entry['wikidata'])} {entry['property']}: `{_code(entry['value'])}`"
    field: Field = entry["field"]
    if "values" in entry:
        values = ", ".join(_value(field, value) for value in entry["values"])
        return f"{_link(entry['wikidata'])}: {LABELS[field]} {values}"
    items = ", ".join(_link(item) for item in entry["wikidata"])
    return f"{LABELS[field]} {_value(field, entry['value'])}: {items}"


def _value(name: Field, value: str) -> str:
    """An ID as shown in a report, linked where the site can be opened to check it."""
    if name == "imdb":
        return f"[{value}](https://www.imdb.com/title/{value}/)"
    if name == "tmdb":
        return f"[{value}](https://www.themoviedb.org/{value})"
    return f"`{value}`"


def _bullets(entries: list[str], limit: int | None) -> list[str]:
    shown = entries if limit is None else entries[:limit]
    lines = [f"- {text}" for text in shown]
    if len(shown) < len(entries):
        lines.append(f"- … and {len(entries) - len(shown)} more")
    return lines


def _link(item: str) -> str:
    if QID_RE.fullmatch(item):
        return f"[{item}](https://www.wikidata.org/wiki/{item})"
    return f"`{_code(item)}`"


def _code(value: str) -> str:
    # Values come from Wikidata verbatim and must not break out of the inline code span.
    return " ".join(value.replace("`", "'").split())
