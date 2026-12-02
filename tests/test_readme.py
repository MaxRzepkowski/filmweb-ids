from __future__ import annotations

import json
from pathlib import Path

import pytest

from filmweb_ids import readme

TEMPLATE = "# Title\n\nIntro.\n\n<!-- last-update:start -->\n<!-- last-update:end -->\n\n## Usage\n"


def write_meta(path: Path, generated_at: str, titles: int) -> Path:
    path.write_text(json.dumps({"generatedAt": generated_at, "counts": {"titles": titles}}))
    return path


def test_status_line() -> None:
    line = readme.status_line("2026-12-07T03:17:05Z", 60354)

    assert line.startswith("Last updated on 2026-12-07 at 03:17 UTC, 60,354 titles ([history](")
    assert line.endswith("/commits/main/v1/filmweb.json)).")


def test_only_the_marked_part_changes() -> None:
    text = readme.with_status(TEMPLATE, "Line.")

    assert text == (
        "# Title\n\nIntro.\n\n<!-- last-update:start -->\nLine.\n<!-- last-update:end -->"
        "\n\n## Usage\n"
    )
    assert readme.with_status(text, "Other.").replace("Other.", "Line.") == text


@pytest.mark.parametrize(
    "text",
    [
        "# Title\n",
        "<!-- last-update:start -->\n",
        "<!-- last-update:end -->\n<!-- last-update:start -->",
    ],
)
def test_missing_markers_are_an_error(text: str) -> None:
    with pytest.raises(readme.ReadmeError, match="markers"):
        readme.with_status(text, "Line.")


def test_refresh_writes_only_when_the_line_differs(tmp_path: Path) -> None:
    path = tmp_path / "README.md"
    path.write_text(TEMPLATE)
    meta = write_meta(tmp_path / "meta.json", "2026-12-07T03:17:05Z", 3)

    assert readme.refresh(path, meta) is True
    assert "2026-12-07 at 03:17 UTC, 3 titles" in path.read_text()
    assert readme.refresh(path, meta) is False

    write_meta(meta, "2026-12-08T03:17:09Z", 4)
    assert readme.refresh(path, meta) is True
    assert "2026-12-08 at 03:17 UTC, 4 titles" in path.read_text()
