"""Turn WDQS rows into title records and the list of Wikidata items that need fixing.

Each record holds one Wikidata item with at most one ID of each kind, and no ID appears in two
records, so a lookup by any ID finds at most one title. Where Wikidata gives more than one
answer, the uncertain ID is left out instead of guessed, and every such case is reported so it
can be fixed at the source. An item Wikidata keeps as several works on purpose (a film in two
parts, a conflation of language versions, a film series) is the exception: its several IDs are
left out the same way but reported apart, as nothing to fix. One TMDB movie ID together with one
TMDB TV series ID is reported apart too: TMDB often lists a TV film both as a movie and as a
miniseries, though a wrong ID looks the same, so each such item is worth one check.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from typing import Literal

from filmweb_ids.wdqs import Row

ENTITY_PREFIX = "http://www.wikidata.org/entity/"

FILMWEB = "P5032"
TMDB_MOVIE = "P4947"
TMDB_TV = "P4983"
IMDB = "P345"

QID_RE = re.compile(r"Q[1-9][0-9]*")
NUMERIC_ID_RE = re.compile(r"[1-9][0-9]*")
IMDB_TITLE_RE = re.compile(r"tt[0-9]{7,}")

TmdbType = Literal["movie", "tv"]
Field = Literal["filmweb", "imdb", "tmdb"]
FIELD_PROPERTIES: dict[Field, str] = {
    "filmweb": FILMWEB,
    "imdb": IMDB,
    "tmdb": f"{TMDB_MOVIE}/{TMDB_TV}",
}


@dataclass(frozen=True, slots=True, order=True)
class TmdbRef:
    type: TmdbType
    id: int

    def __str__(self) -> str:
        return f"{self.type}/{self.id}"


@dataclass(frozen=True, slots=True)
class Title:
    wikidata: str
    filmweb: int
    imdb: str | None
    tmdb: TmdbRef | None


@dataclass(frozen=True, slots=True)
class MultipleValues:
    """An item with several IDs of one kind; the item gets none of them.

    A TMDB movie ID together with a TMDB TV series ID counts as several. For ``filmweb`` the
    whole item is left out, as a record needs its Filmweb ID.
    """

    item: str
    field: Field
    values: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SharedValue:
    """One ID on several items; it is left out of all of them.

    For ``filmweb`` the items themselves are left out.
    """

    field: Field
    value: str
    items: tuple[str, ...]


@dataclass(frozen=True, slots=True, order=True)
class InvalidValue:
    """A value that does not match the format of its property; it is ignored."""

    item: str
    property: str
    value: str


@dataclass(frozen=True, slots=True)
class Issues:
    multiple_values: tuple[MultipleValues, ...] = ()
    shared_values: tuple[SharedValue, ...] = ()
    invalid_values: tuple[InvalidValue, ...] = ()
    several_works: tuple[MultipleValues, ...] = ()
    """Several IDs on an item kept as several works, one for each: left out, but intended."""
    movie_and_tv: tuple[MultipleValues, ...] = ()
    """One TMDB movie ID and one TMDB TV series ID on an item: ``tmdb`` is null."""


@dataclass(frozen=True, slots=True)
class BuildResult:
    titles: tuple[Title, ...]
    """In ascending order of the Filmweb ID."""
    issues: Issues


@dataclass(slots=True)
class _Item:
    filmweb: set[int] = field(default_factory=set)
    tmdb: set[TmdbRef] = field(default_factory=set)
    imdb: set[str] = field(default_factory=set)
    several_works: bool = False


def build(rows: Iterable[Row]) -> BuildResult:
    items, invalid = _collect(rows)
    multiple: list[MultipleValues] = []
    several_works: list[MultipleValues] = []
    movie_and_tv: list[MultipleValues] = []
    shared: list[SharedValue] = []

    # One value per field within an item.
    candidates: list[Title] = []
    for qid, item in items.items():
        found = several_works if item.several_works else multiple
        filmweb = _single(item.filmweb, qid, "filmweb", found)
        imdb = _single(item.imdb, qid, "imdb", found)
        if _same_number_as_movie_and_tv(item.tmdb):
            tmdb_found = multiple
        elif item.several_works:
            tmdb_found = several_works
        elif _one_movie_one_tv(item.tmdb):
            tmdb_found = movie_and_tv
        else:
            tmdb_found = multiple
        tmdb = _single(item.tmdb, qid, "tmdb", tmdb_found)
        if filmweb is not None:
            candidates.append(Title(qid, filmweb, imdb, tmdb))

    # One item per value. Records losing their Filmweb ID go first, so that a dropped record
    # cannot take an IMDb or TMDB ID away from another one.
    shared_filmweb = _shared(candidates, "filmweb", lambda title: title.filmweb, shared)
    titles = [title for title in candidates if title.filmweb not in shared_filmweb]
    shared_imdb = _shared(titles, "imdb", lambda title: title.imdb, shared)
    shared_tmdb = _shared(titles, "tmdb", lambda title: title.tmdb, shared)
    titles = [
        replace(
            title,
            imdb=None if title.imdb in shared_imdb else title.imdb,
            tmdb=None if title.tmdb in shared_tmdb else title.tmdb,
        )
        for title in titles
    ]

    return BuildResult(
        titles=tuple(sorted(titles, key=lambda title: title.filmweb)),
        issues=Issues(
            multiple_values=tuple(
                sorted(multiple, key=lambda issue: (qid_number(issue.item), issue.field))
            ),
            several_works=tuple(
                sorted(several_works, key=lambda issue: (qid_number(issue.item), issue.field))
            ),
            movie_and_tv=tuple(sorted(movie_and_tv, key=lambda issue: qid_number(issue.item))),
            shared_values=tuple(
                sorted(shared, key=lambda issue: (issue.field, value_key(issue.value)))
            ),
            invalid_values=tuple(
                sorted(invalid, key=lambda issue: (qid_number(issue.item), issue))
            ),
        ),
    )


def _collect(rows: Iterable[Row]) -> tuple[dict[str, _Item], set[InvalidValue]]:
    """Group well-formed values by item; set aside the malformed ones."""
    items: dict[str, _Item] = defaultdict(_Item)
    invalid: set[InvalidValue] = set()
    for row in rows:
        qid = _qid(row.item)
        if qid is None:
            invalid.add(InvalidValue(row.item, "item", row.item))
            continue
        item = items[qid]
        if row.several:
            item.several_works = True
        for prop, value in (
            (FILMWEB, row.filmweb),
            (TMDB_MOVIE, row.tmdb_movie),
            (TMDB_TV, row.tmdb_tv),
            (IMDB, row.imdb),
        ):
            if value and not _add(item, prop, value):
                invalid.add(InvalidValue(qid, prop, value))
    return items, invalid


def _same_number_as_movie_and_tv(refs: set[TmdbRef]) -> bool:
    """One TMDB number given both as a movie and as a TV series: a copying slip, never intended,
    since TMDB numbers movies and series separately."""
    movies = {ref.id for ref in refs if ref.type == "movie"}
    return any(ref.type == "tv" and ref.id in movies for ref in refs)


def _one_movie_one_tv(refs: set[TmdbRef]) -> bool:
    return len(refs) == 2 and {ref.type for ref in refs} == {"movie", "tv"}


def _single[T](values: set[T], qid: str, name: Field, multiple: list[MultipleValues]) -> T | None:
    if len(values) == 1:
        return next(iter(values))
    if len(values) > 1:
        shown = sorted((str(value) for value in values), key=value_key)
        multiple.append(MultipleValues(qid, name, tuple(shown)))
    return None


def _shared[T](
    titles: list[Title],
    name: Field,
    value_of: Callable[[Title], T | None],
    shared: list[SharedValue],
) -> set[T]:
    """Find the values held by several titles and report them."""
    holders: dict[T, list[str]] = defaultdict(list)
    for title in titles:
        value = value_of(title)
        if value is not None:
            holders[value].append(title.wikidata)
    found = set()
    for value, qids in holders.items():
        if len(qids) > 1:
            found.add(value)
            shared.append(SharedValue(name, str(value), tuple(sorted(qids, key=qid_number))))
    return found


def _add(item: _Item, prop: str, value: str) -> bool:
    """Record a well-formed value on ``item``; return False for a malformed one."""
    if prop == IMDB:
        if IMDB_TITLE_RE.fullmatch(value) is None:
            return False
        item.imdb.add(value)
        return True
    if NUMERIC_ID_RE.fullmatch(value) is None:
        return False
    number = int(value)
    if prop == FILMWEB:
        item.filmweb.add(number)
    else:
        item.tmdb.add(TmdbRef("movie" if prop == TMDB_MOVIE else "tv", number))
    return True


def _qid(uri: str) -> str | None:
    if not uri.startswith(ENTITY_PREFIX):
        return None
    qid = uri.removeprefix(ENTITY_PREFIX)
    return qid if QID_RE.fullmatch(qid) else None


def qid_number(qid: str) -> int:
    """Sort key placing Q2 before Q10; values that are not QIDs go last."""
    return int(qid[1:]) if QID_RE.fullmatch(qid) else 1 << 62


def value_key(value: str) -> tuple[str, int, str]:
    """Sort key for a shown ID: ``187``, ``tt0120338`` or ``movie/597``, numbers numerically."""
    prefix, _, number = value.rpartition("/")
    digits = number.removeprefix("tt")
    return (prefix, int(digits) if digits.isdigit() else -1, value)
