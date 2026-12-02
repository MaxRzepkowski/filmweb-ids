from __future__ import annotations

import gzip
import urllib.parse
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime

import pytest

from filmweb_ids import wdqs
from filmweb_ids.wdqs import HttpResponse, MalformedResponseError, Row, WdqsError

NOW = datetime(2026, 12, 7, 3, 17, tzinfo=UTC)
CSV_BODY = "item,fw,tm,tv,imdb,several\r\nhttp://www.wikidata.org/entity/Q1,1,2,,tt0000001,\r\n"


@dataclass
class FakeTransport:
    """Replays scripted responses; an exception instance is raised instead of returned."""

    script: list[HttpResponse | Exception]
    calls: list[tuple[str, dict[str, str], float]] = field(default_factory=list)

    def __call__(self, url: str, headers: Mapping[str, str], timeout: float) -> HttpResponse:
        self.calls.append((url, dict(headers), timeout))
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


@dataclass
class FakeSleep:
    delays: list[float] = field(default_factory=list)

    def __call__(self, seconds: float) -> None:
        self.delays.append(seconds)


def ok(body: str = CSV_BODY) -> HttpResponse:
    return HttpResponse(200, {"content-type": "text/csv"}, body.encode())


def status(code: int, headers: Mapping[str, str] | None = None) -> HttpResponse:
    return HttpResponse(code, dict(headers or {}), b"<html>error</html>")


def run(script: list[HttpResponse | Exception]) -> tuple[str, FakeTransport, FakeSleep]:
    transport, sleep = FakeTransport(script), FakeSleep()
    text = wdqs.fetch(transport=transport, sleep=sleep, now=lambda: NOW)
    return text, transport, sleep


def test_sends_one_identified_get_with_the_query() -> None:
    text, transport, sleep = run([ok()])

    assert text == CSV_BODY
    assert sleep.delays == []
    [(url, headers, timeout)] = transport.calls
    base, _, query_string = url.partition("?")
    assert base == "https://query.wikidata.org/sparql"
    assert urllib.parse.parse_qs(query_string) == {"query": [wdqs.QUERY]}
    assert headers["Accept"] == "text/csv"
    assert headers["User-Agent"].startswith("filmweb-ids/")
    assert "(+https://github.com/" in headers["User-Agent"]
    assert timeout > 60


def test_query_is_flat_and_uses_truthy_statements() -> None:
    query = wdqs.QUERY.upper()
    for forbidden in ("COUNT", "GROUP BY", "ORDER BY", "DISTINCT"):
        assert forbidden not in query
    for prop in ("P5032", "P4947", "P4983", "P345"):
        assert f"WDT:{prop} " in query


def test_query_marks_items_kept_as_several_works() -> None:
    for kind in ("Q127402430", "Q14946528", "Q24856"):
        assert f"wd:{kind}" in wdqs.QUERY
    assert "OPTIONAL { ?item wdt:P31 ?several . VALUES ?several {" in wdqs.QUERY
    assert wdqs.COLUMNS[-1] == "several"


def test_decompresses_gzip() -> None:
    response = HttpResponse(200, {"content-encoding": "gzip"}, gzip.compress(CSV_BODY.encode()))

    text, _, _ = run([response])

    assert text == CSV_BODY


def test_429_waits_for_retry_after_seconds() -> None:
    text, transport, sleep = run([status(429, {"retry-after": "42"}), ok()])

    assert text == CSV_BODY
    assert sleep.delays == [42.0]
    assert len(transport.calls) == 2


def test_429_waits_for_retry_after_date() -> None:
    _, _, sleep = run([status(429, {"retry-after": "Mon, 07 Dec 2026 03:19:00 GMT"}), ok()])

    assert sleep.delays == [120.0]


def test_429_without_retry_after_waits_a_default() -> None:
    _, _, sleep = run([status(429), ok()])

    assert sleep.delays == [wdqs.DEFAULT_RETRY_AFTER_SECONDS]


def test_429_asking_for_a_very_long_wait_fails_without_waiting() -> None:
    with pytest.raises(WdqsError, match="not waiting"):
        run([status(429, {"retry-after": "3600"})])


@pytest.mark.parametrize("code", [500, 502, 503, 504])
def test_5xx_is_retried_with_growing_backoff(code: int) -> None:
    text, _, sleep = run([status(code), status(code), status(code), ok()])

    assert text == CSV_BODY
    assert sleep.delays == list(wdqs.BACKOFF_SECONDS)
    assert sleep.delays == sorted(sleep.delays)


def test_timeout_is_retried() -> None:
    text, _, sleep = run([TimeoutError("read timed out"), ok()])

    assert text == CSV_BODY
    assert sleep.delays == [wdqs.BACKOFF_SECONDS[0]]


def test_gives_up_after_three_retries() -> None:
    script: list[HttpResponse | Exception] = [status(503)] * 4
    transport, sleep = FakeTransport(script), FakeSleep()

    with pytest.raises(WdqsError, match="giving up after 4 attempts"):
        wdqs.fetch(transport=transport, sleep=sleep, now=lambda: NOW)

    assert len(transport.calls) == 4
    assert len(sleep.delays) == 3


@pytest.mark.parametrize("code", [400, 403, 404, 414])
def test_other_4xx_is_never_retried(code: int) -> None:
    transport, sleep = FakeTransport([status(code)]), FakeSleep()

    with pytest.raises(WdqsError, match=f"HTTP {code}"):
        wdqs.fetch(transport=transport, sleep=sleep, now=lambda: NOW)

    assert len(transport.calls) == 1
    assert sleep.delays == []


def test_other_network_errors_are_not_retried() -> None:
    transport = FakeTransport([WdqsError("request failed: connection refused")])

    with pytest.raises(WdqsError, match="connection refused"):
        wdqs.fetch(transport=transport, sleep=FakeSleep(), now=lambda: NOW)

    assert len(transport.calls) == 1


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("0", 0.0),
        (" 7 ", 7.0),
        ("Mon, 07 Dec 2026 03:17:30 GMT", 30.0),
        ("Mon, 07 Dec 2026 03:00:00 GMT", 0.0),
        ("soon", wdqs.DEFAULT_RETRY_AFTER_SECONDS),
        (None, wdqs.DEFAULT_RETRY_AFTER_SECONDS),
    ],
)
def test_retry_after_parsing(value: str | None, expected: float) -> None:
    assert wdqs.retry_after_seconds(value, NOW) == expected


def test_parse_csv(wdqs_csv: str) -> None:
    rows = wdqs.parse_csv(wdqs_csv)

    assert rows[0] == Row(
        "http://www.wikidata.org/entity/Q44578", "187", "597", "", "tt0120338", ""
    )
    assert rows[-1].several == "http://www.wikidata.org/entity/Q127402430"
    assert len(rows) == 16


def test_parse_csv_without_rows() -> None:
    assert wdqs.parse_csv("item,fw,tm,tv,imdb,several\r\n") == []


@pytest.mark.parametrize("text", ["", "item,fw\r\n", "fw,item,tm,tv,imdb\r\n"])
def test_parse_csv_rejects_an_unexpected_header(text: str) -> None:
    with pytest.raises(MalformedResponseError, match="header"):
        wdqs.parse_csv(text)


def test_parse_csv_rejects_a_truncated_response() -> None:
    text = CSV_BODY + "java.util.concurrent.TimeoutException\r\n"

    with pytest.raises(MalformedResponseError, match="line 3"):
        wdqs.parse_csv(text)
