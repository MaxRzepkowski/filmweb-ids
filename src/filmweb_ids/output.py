"""Render the published files byte for byte deterministically.

The same Wikidata content always yields the same bytes, so a git diff of the data shows only
real changes. The map holds one record per line for the same reason, and the run date lives in
``meta.json``, which is rewritten only together with a change.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

from filmweb_ids.build import BuildResult, Issues, Title
from filmweb_ids.wdqs import ENDPOINT, QUERY

SCHEMA_VERSION = 1
MAPPING_FILE = "filmweb.json"
META_FILE = "meta.json"
SCHEMA_FILE = "filmweb.schema.json"
HEADER: dict[str, Any] = {
    "schemaVersion": SCHEMA_VERSION,
    "source": "Wikidata",
    "license": "CC0-1.0",
}


@dataclass(frozen=True, slots=True)
class Stats:
    titles: int
    with_tmdb: int
    with_tmdb_movie: int
    with_tmdb_tv: int
    with_imdb_only: int
    without_tmdb_or_imdb: int


def stats(titles: tuple[Title, ...]) -> Stats:
    movie = tv = imdb_only = neither = 0
    for title in titles:
        if title.tmdb is not None:
            movie += title.tmdb.type == "movie"
            tv += title.tmdb.type == "tv"
        elif title.imdb is not None:
            imdb_only += 1
        else:
            neither += 1
    return Stats(
        titles=len(titles),
        with_tmdb=movie + tv,
        with_tmdb_movie=movie,
        with_tmdb_tv=tv,
        with_imdb_only=imdb_only,
        without_tmdb_or_imdb=neither,
    )


def record(title: Title) -> dict[str, Any]:
    return {
        "wikidata": title.wikidata,
        "filmweb": title.filmweb,
        "imdb": title.imdb,
        "tmdb": None if title.tmdb is None else {"type": title.tmdb.type, "id": title.tmdb.id},
    }


def render_mapping(titles: tuple[Title, ...]) -> str:
    """``filmweb.json``: the common header, then one title record per line."""
    lines = ["{"]
    lines += [f"  {_dump(key)}: {_dump(value)}," for key, value in HEADER.items()]
    if not titles:
        lines.append('  "titles": []')
    else:
        lines.append('  "titles": [')
        last = len(titles) - 1
        lines += [
            f"    {_dump(record(title))}{',' if index < last else ''}"
            for index, title in enumerate(titles)
        ]
        lines.append("  ]")
    lines.append("}")
    return "\n".join(lines) + "\n"


def schema_text() -> str:
    """The JSON Schema published beside the map; the tests check the map against it."""
    return resources.files("filmweb_ids").joinpath(SCHEMA_FILE).read_text(encoding="utf-8")


def meta_content(result: BuildResult) -> dict[str, Any]:
    """Everything in ``meta.json`` except the run date."""
    counts = stats(result.titles)
    return {
        "schemaVersion": SCHEMA_VERSION,
        "source": {"name": "Wikidata", "endpoint": ENDPOINT, "query": QUERY},
        "counts": {
            "titles": counts.titles,
            "withTmdb": counts.with_tmdb,
            "withTmdbMovie": counts.with_tmdb_movie,
            "withTmdbTv": counts.with_tmdb_tv,
            "withImdbOnly": counts.with_imdb_only,
            "withoutTmdbOrImdb": counts.without_tmdb_or_imdb,
        },
        "issues": _issues(result.issues),
    }


def render_meta(content: dict[str, Any], generated_at: str) -> str:
    document = {"schemaVersion": content["schemaVersion"], "generatedAt": generated_at}
    document.update((key, value) for key, value in content.items() if key != "schemaVersion")
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"


def meta_without_date(text: str) -> dict[str, Any] | None:
    """Parse a published ``meta.json`` for comparison; None if it is unreadable."""
    try:
        document = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(document, dict):
        return None
    document.pop("generatedAt", None)
    return document


def _issues(issues: Issues) -> dict[str, list[dict[str, Any]]]:
    return {
        "multipleValues": [
            {"wikidata": issue.item, "field": issue.field, "values": list(issue.values)}
            for issue in issues.multiple_values
        ],
        "sharedValues": [
            {"field": issue.field, "value": issue.value, "wikidata": list(issue.items)}
            for issue in issues.shared_values
        ],
        "invalidValues": [
            {"wikidata": issue.item, "property": issue.property, "value": issue.value}
            for issue in issues.invalid_values
        ],
        "severalWorks": [
            {"wikidata": issue.item, "field": issue.field, "values": list(issue.values)}
            for issue in issues.several_works
        ],
        "movieAndTv": [
            {"wikidata": issue.item, "field": issue.field, "values": list(issue.values)}
            for issue in issues.movie_and_tv
        ],
    }


def _dump(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(", ", ": "))


def write_atomic(path: Path, text: str) -> None:
    """Replace ``path`` so readers never see a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as file:
            file.write(text)
        # mkstemp creates the file private to its owner; published files are meant to be read.
        Path(temporary).chmod(0o644)
        Path(temporary).replace(path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
