"""The published JSON Schema describes exactly what the generator writes."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from filmweb_ids.build import Title, TmdbRef
from filmweb_ids.output import render_mapping, schema_text

REPO = Path(__file__).parent.parent
SCHEMA: dict[str, Any] = json.loads(schema_text())
VALIDATOR = jsonschema.Draft202012Validator(SCHEMA)

VALID: dict[str, Any] = json.loads(
    render_mapping(
        (
            Title("Q44578", 187, "tt0120338", TmdbRef("movie", 597)),
            Title("Q600", 6000, None, None),
            Title("Q20922", 31453, None, TmdbRef("tv", 1992)),
        )
    )
)


def broken(path: list[str | int], value: Any) -> dict[str, Any]:
    """VALID with the value at ``path`` replaced; the ``...`` sentinel deletes it."""
    document = copy.deepcopy(VALID)
    target: Any = document
    for key in path[:-1]:
        target = target[key]
    if value is ...:
        del target[path[-1]]
    else:
        target[path[-1]] = value
    return document


INVALID = [
    pytest.param(broken(["schemaVersion"], 2), id="schema version"),
    pytest.param(broken(["schemaVersion"], True), id="schema version as boolean"),
    pytest.param(broken(["license"], "MIT"), id="license"),
    pytest.param(broken(["titles"], ...), id="missing titles"),
    pytest.param(broken(["titles"], {}), id="titles as object"),
    pytest.param(broken(["titles", 0, "wikidata"], "L5"), id="wikidata not a QID"),
    pytest.param(broken(["titles", 0, "wikidata"], ...), id="missing wikidata"),
    pytest.param(broken(["titles", 0, "filmweb"], "187"), id="filmweb as string"),
    pytest.param(broken(["titles", 0, "filmweb"], [187]), id="filmweb as array"),
    pytest.param(broken(["titles", 0, "filmweb"], 0), id="filmweb zero"),
    pytest.param(broken(["titles", 0, "filmweb"], None), id="filmweb null"),
    pytest.param(broken(["titles", 0, "imdb"], "nm0000001"), id="imdb not a title"),
    pytest.param(broken(["titles", 0, "imdb"], ...), id="missing imdb"),
    pytest.param(broken(["titles", 0, "tmdb"], ...), id="missing tmdb"),
    pytest.param(broken(["titles", 0, "tmdb"], []), id="tmdb as array"),
    pytest.param(broken(["titles", 0, "tmdb", "type"], "show"), id="tmdb type"),
    pytest.param(broken(["titles", 0, "tmdb", "type"], ...), id="tmdb without type"),
    pytest.param(broken(["titles", 0, "tmdb", "id"], 0), id="tmdb id zero"),
    pytest.param(broken(["titles", 0, "tmdb", "id"], "597"), id="tmdb id as string"),
    pytest.param(broken(["titles", 0, "tmdb", "id"], 1.5), id="tmdb id fractional"),
]


def test_schema_is_a_valid_json_schema() -> None:
    jsonschema.Draft202012Validator.check_schema(SCHEMA)


def test_generated_map_matches_the_schema() -> None:
    VALIDATOR.validate(VALID)


def test_unknown_fields_are_allowed() -> None:
    document = broken(["titles", 0, "letterboxd"], "titanic-1997")
    document["generator"] = "test"

    VALIDATOR.validate(document)


@pytest.mark.parametrize("document", INVALID)
def test_schema_rejects_what_the_generator_never_writes(document: dict[str, Any]) -> None:
    assert not VALIDATOR.is_valid(document)


def test_published_files_match_the_schema() -> None:
    published = REPO / "v1"
    if not (published / "filmweb.json").exists():
        pytest.skip("no published map yet")
    assert (published / "filmweb.schema.json").read_text(encoding="utf-8") == schema_text()
    VALIDATOR.validate(json.loads((published / "filmweb.json").read_text(encoding="utf-8")))
