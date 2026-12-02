"""Client for the Wikidata Query Service (WDQS).

WDQS limits every query to 60 s and every client (IP + User-Agent) to a budget of query time.
The client therefore sends a single flat query, identifies itself, honours ``Retry-After`` on
429 and retries only what is transient: timeouts and 5xx, at most a few times with a growing
pause. Any other 4xx means the request itself is wrong, so repeating it would only waste the
shared budget.
"""

from __future__ import annotations

import csv
import gzip
import io
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Protocol

from filmweb_ids import REPO_URL, __version__

ENDPOINT = "https://query.wikidata.org/sparql"
USER_AGENT = f"filmweb-ids/{__version__} (+{REPO_URL})"

# Truthy statements only (wdt:), so deprecated values never reach the map. Everything else
# (grouping, counting, sorting) happens in code: aggregation on the server risks the 60 s limit.
# ?several marks an item Wikidata keeps as several works on purpose, holding the IDs of each: a film
# in two parts (Q127402430), a conflation (Q14946528) such as language versions shot separately,
# or a film series (Q24856). Several IDs there are intended, not an error.
QUERY = """\
SELECT ?item ?fw ?tm ?tv ?imdb ?several WHERE {
  ?item wdt:P5032 ?fw .
  OPTIONAL { ?item wdt:P4947 ?tm }
  OPTIONAL { ?item wdt:P4983 ?tv }
  OPTIONAL { ?item wdt:P345 ?imdb }
  OPTIONAL { ?item wdt:P31 ?several . VALUES ?several { wd:Q127402430 wd:Q14946528 wd:Q24856 } }
}
"""

COLUMNS = ("item", "fw", "tm", "tv", "imdb", "several")

# Longer than the server-side limit, so a slow but successful query is not cut short by us.
TIMEOUT_SECONDS = 90.0
MAX_RETRIES = 3
BACKOFF_SECONDS = (10.0, 30.0, 90.0)
DEFAULT_RETRY_AFTER_SECONDS = 60.0
# A longer requested pause means the client is throttled for good; failing is better than
# keeping a scheduled job alive for an hour.
MAX_RETRY_AFTER_SECONDS = 900.0

log = logging.getLogger(__name__)


class WdqsError(Exception):
    """The query could not be answered."""


class MalformedResponseError(WdqsError):
    """The response does not have the shape the query asks for."""


@dataclass(frozen=True, slots=True)
class HttpResponse:
    status: int
    headers: Mapping[str, str]
    """Header names in lower case."""
    body: bytes


class Transport(Protocol):
    """Performs one GET request; raises ``TimeoutError`` when the request times out."""

    def __call__(self, url: str, headers: Mapping[str, str], timeout: float) -> HttpResponse: ...


def urllib_transport(url: str, headers: Mapping[str, str], timeout: float) -> HttpResponse:
    request = urllib.request.Request(url, headers=dict(headers), method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return HttpResponse(response.status, _lower_keys(response.headers), response.read())
    except urllib.error.HTTPError as error:
        return HttpResponse(error.code, _lower_keys(error.headers), error.read())
    except urllib.error.URLError as error:
        if isinstance(error.reason, TimeoutError):
            raise TimeoutError(str(error.reason)) from error
        raise WdqsError(f"request failed: {error.reason}") from error


class _Headers(Protocol):
    def items(self) -> Iterable[tuple[str, str]]: ...


def _lower_keys(headers: _Headers | None) -> dict[str, str]:
    if headers is None:
        return {}
    return {name.lower(): value for name, value in headers.items()}


@dataclass(frozen=True, slots=True)
class Row:
    """One result row; an unbound OPTIONAL value is an empty string."""

    item: str
    filmweb: str
    tmdb_movie: str
    tmdb_tv: str
    imdb: str
    several: str
    """Non-empty when the item is kept as several works on purpose."""


def fetch(
    query: str = QUERY,
    *,
    transport: Transport = urllib_transport,
    sleep: Callable[[float], None] = time.sleep,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    user_agent: str = USER_AGENT,
) -> str:
    """Run ``query`` and return the CSV response body."""
    url = f"{ENDPOINT}?{urllib.parse.urlencode({'query': query})}"
    headers = {"Accept": "text/csv", "Accept-Encoding": "gzip", "User-Agent": user_agent}
    retries = 0
    while True:
        try:
            response = transport(url, headers, TIMEOUT_SECONDS)
        except TimeoutError:
            reason = "timeout"
            delay = BACKOFF_SECONDS[min(retries, len(BACKOFF_SECONDS) - 1)]
        else:
            if response.status == 200:
                return _decode(response)
            if response.status == 429:
                reason = "HTTP 429"
                delay = retry_after_seconds(response.headers.get("retry-after"), now())
            elif 500 <= response.status <= 599:
                reason = f"HTTP {response.status}"
                delay = BACKOFF_SECONDS[min(retries, len(BACKOFF_SECONDS) - 1)]
            else:
                raise WdqsError(f"HTTP {response.status}: {_snippet(response.body)}")

        if retries >= MAX_RETRIES:
            raise WdqsError(f"giving up after {retries + 1} attempts, last: {reason}")
        if delay > MAX_RETRY_AFTER_SECONDS:
            raise WdqsError(f"{reason}, server asks to wait {delay:.0f} s; not waiting that long")
        retries += 1
        log.warning("%s, retry %d/%d in %.0f s", reason, retries, MAX_RETRIES, delay)
        sleep(delay)


def retry_after_seconds(value: str | None, now: datetime) -> float:
    """Parse ``Retry-After`` given either as seconds or as an HTTP date."""
    if value is None:
        return DEFAULT_RETRY_AFTER_SECONDS
    value = value.strip()
    if value.isdigit():
        return float(value)
    try:
        moment = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return DEFAULT_RETRY_AFTER_SECONDS
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return max(0.0, (moment - now).total_seconds())


def _decode(response: HttpResponse) -> str:
    body = response.body
    if response.headers.get("content-encoding", "").lower() == "gzip":
        body = gzip.decompress(body)
    try:
        return body.decode("utf-8")
    except UnicodeDecodeError as error:
        raise MalformedResponseError("response is not UTF-8") from error


def _snippet(body: bytes, limit: int = 300) -> str:
    text = body[:limit].decode("utf-8", errors="replace")
    return " ".join(text.split())


def parse_csv(text: str) -> list[Row]:
    """Parse a WDQS CSV response to the query's rows.

    WDQS reports a query that times out mid-stream by appending an error to an HTTP 200 body,
    so any row of the wrong width rejects the whole response instead of being skipped.
    """
    reader = csv.reader(io.StringIO(text, newline=""))
    header = next(reader, None)
    if header is None or tuple(header) != COLUMNS:
        raise MalformedResponseError(f"unexpected header: {header!r}")
    rows = []
    for line_number, fields in enumerate(reader, start=2):
        if len(fields) != len(COLUMNS):
            raise MalformedResponseError(
                f"line {line_number}: expected {len(COLUMNS)} fields, got {fields!r}"
            )
        rows.append(Row(*fields))
    return rows
