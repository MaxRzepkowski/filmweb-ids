"""Command line entry point: ``filmweb-ids build --out v1``."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from filmweb_ids import __version__, guard, readme, wdqs
from filmweb_ids.publish import publish

EXIT_OK = 0
EXIT_REJECTED = 1
EXIT_FAILED = 2

log = logging.getLogger("filmweb_ids")


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s", stream=sys.stderr)
    return _build(args)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="filmweb-ids", description="Build the Filmweb ID map from Wikidata."
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    build = commands.add_parser("build", help="query Wikidata and update the published files")
    build.add_argument("--out", type=Path, required=True, help="directory with the published files")
    build.add_argument(
        "--input",
        type=Path,
        help="read a saved WDQS CSV response instead of querying Wikidata",
    )
    build.add_argument(
        "--save-response",
        type=Path,
        help="also save the raw WDQS CSV response here, to rebuild later without a new query",
    )
    build.add_argument(
        "--fixes",
        type=Path,
        help="also write the list of Wikidata items to fix to this Markdown file",
    )
    build.add_argument(
        "--readme",
        type=Path,
        help="also keep the last-update line of this README in step with the map",
    )
    build.add_argument(
        "--max-drop",
        type=_fraction,
        default=guard.DEFAULT_MAX_DROP,
        help="refuse to publish if the number of titles falls by more than this fraction "
        "(default: %(default)s)",
    )
    return parser


def _fraction(value: str) -> float:
    number = float(value)
    if not 0 <= number <= 1:
        raise argparse.ArgumentTypeError("must be between 0 and 1")
    return number


def _build(args: argparse.Namespace) -> int:
    if args.readme is not None:
        try:
            readme.check(args.readme)
        except (readme.ReadmeError, OSError) as error:
            log.error("cannot update %s: %s", args.readme, error)
            return EXIT_FAILED

    try:
        if args.input is not None:
            text = args.input.read_text(encoding="utf-8")
        else:
            log.info("querying %s", wdqs.ENDPOINT)
            text = wdqs.fetch()
            if args.save_response is not None:
                args.save_response.write_text(text, encoding="utf-8")
        rows = wdqs.parse_csv(text)
    except (wdqs.WdqsError, OSError) as error:
        log.error("could not get data from Wikidata: %s", error)
        return EXIT_FAILED

    log.info("received %d rows", len(rows))
    outcome = publish(
        rows,
        args.out,
        now=datetime.now(UTC),
        max_drop=args.max_drop,
        fixes_path=args.fixes,
        readme_path=args.readme,
    )
    _emit(outcome.report)
    if outcome.status == "rejected":
        log.error("map rejected by the publication guard; see the summary")
        return EXIT_REJECTED
    log.info("map %s", outcome.status)
    return EXIT_OK


def _emit(summary: str) -> None:
    """Write the summary to the GitHub Actions job page when running there, else to stdout."""
    target = os.environ.get("GITHUB_STEP_SUMMARY")
    if target:
        with Path(target).open("a", encoding="utf-8") as file:
            file.write(summary)
    else:
        sys.stdout.write(summary)


if __name__ == "__main__":
    sys.exit(main())
