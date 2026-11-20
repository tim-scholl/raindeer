"""The Finlex client on `httpx2.MockTransport`: listing and paging, fetching, headers, gzip, the
pause between requests, retries and typed errors (task 5.2, ADR-0020). No test reaches Finlex."""

import gzip
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from typing import Any

import httpx2
import pytest

from raindeer.config import Settings
from raindeer.corpus.finlex import (
    FINLEX_BASE_URL,
    FinlexClient,
    FinlexConfigMissingError,
    FinlexNotFoundError,
    FinlexRequestError,
    FinlexResponseError,
    FinlexUnavailableError,
    ListedVersion,
    page_url,
    page_url_of,
)
from raindeer.domain.corpus import Language

USER_AGENT = "raindeer-corpus/0.1 (test)"
SENTINEL = "SENTINEL-finlex-body-7c2e"
XML = b'<?xml version="1.0" encoding="UTF-8"?><akomaNtoso>TEST</akomaNtoso>'
UNUSED_DATABASE_URL = "postgresql://raindeer:unused@127.0.0.1:1/raindeer"
CONSOLIDATED = f"{FINLEX_BASE_URL}/akn/fi/act/statute-consolidated"

type Handler = Callable[[httpx2.Request], httpx2.Response]


@dataclass
class FakeTime:
    """A monotonic clock that only `sleep` moves, so pauses and backoff are recorded exactly."""

    now: float = 1000.0
    delays: list[float] = field(default_factory=list)

    def clock(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.delays.append(seconds)
        self.now += seconds


@dataclass
class Scripted:
    """Answers requests in order and records them."""

    replies: list[httpx2.Response | Exception]
    requests: list[httpx2.Request] = field(default_factory=list)

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def _client(handler: Handler, time: FakeTime | None = None, **options: Any) -> FinlexClient:
    time = time or FakeTime()
    return FinlexClient(
        user_agent=USER_AGENT,
        transport=httpx2.MockTransport(handler),
        sleep=time.sleep,
        clock=time.clock,
        **options,
    )


def _xml(body: bytes = XML, **headers: str) -> httpx2.Response:
    return httpx2.Response(
        200, content=body, headers={"content-type": "application/xml;charset=UTF-8", **headers}
    )


def _status(code: int, **headers: str) -> httpx2.Response:
    return httpx2.Response(code, text=f"error page {SENTINEL}", headers=headers)


def _listing(*names: str) -> httpx2.Response:
    """A listing page; each name is `{year}/{number}/{lang}@{version}`."""
    items = [{"akn_uri": f"{CONSOLIDATED}/{name}", "status": "MODIFIED"} for name in names]
    return httpx2.Response(
        200, content=json.dumps(items).encode(), headers={"content-type": "application/json"}
    )


# --- Listing --------------------------------------------------------------------------------


async def test_listing_pages_by_ten_and_keeps_one_language_sorted() -> None:
    page_1 = [f"2014/938/{lang}@2020{n:04d}" for n in range(1, 6) for lang in ("swe", "fin")]
    page_2 = ["2014/938/fin@", "2014/938/swe@", "2014/938/fin@20150010"]
    script = Scripted([_listing(*page_1), _listing(*page_2)])
    async with _client(script) as client:
        versions = await client.list_versions("938/2014", Language.FIN)

    assert [v.version for v in versions] == [
        "",
        "20150010",
        "20200001",
        "20200002",
        "20200003",
        "20200004",
        "20200005",
    ]
    assert all(v == ListedVersion(Language.FIN, v.version, "MODIFIED") for v in versions)
    pages = [dict(request.url.params) for request in script.requests]
    assert pages == [
        {
            "documentNumber": "938",
            "startYear": "2014",
            "endYear": "2014",
            "format": "json",
            "page": str(page),
            "limit": "10",
        }
        for page in (1, 2)
    ]
    assert all(r.url.path.endswith("/statute-consolidated/list") for r in script.requests)


async def test_a_full_last_page_ends_at_the_next_empty_page() -> None:
    full = [f"2003/13/{lang}@2020{n:04d}" for n in range(1, 6) for lang in ("fin", "swe")]
    script = Scripted([_listing(*full), _listing()])
    async with _client(script) as client:
        versions = await client.list_versions("13/2003", Language.SWE)

    assert len(versions) == 5
    assert len(script.requests) == 2


async def test_the_listing_skips_other_statutes_and_repeats() -> None:
    # `documentNumber` is Finlex's filter; the client keeps only the statute it asked for.
    script = Scripted(
        [_listing("2014/938/fin@20240836", "2014/9380/fin@", "2014/938/fin@20240836")]
    )
    async with _client(script) as client:
        versions = await client.list_versions("938/2014", Language.FIN)

    assert [v.version for v in versions] == ["20240836"]


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        b'{"akn_uri": "x"}',
        b'[{"status": "MODIFIED"}]',
        json.dumps([{"akn_uri": f"{CONSOLIDATED}/2014/938/fin@2024", "status": "M"}]).encode(),
        json.dumps([{"akn_uri": "https://example.invalid/other", "status": "M"}]).encode(),
    ],
)
async def test_a_listing_that_does_not_parse_is_a_response_error(body: bytes) -> None:
    script = Scripted([httpx2.Response(200, content=body)])
    async with _client(script) as client:
        with pytest.raises(FinlexResponseError):
            await client.list_versions("938/2014", Language.FIN)


async def test_the_listing_gives_up_after_too_many_pages() -> None:
    full = [f"2014/938/fin@2020{n:04d}" for n in range(1, 11)]
    script = Scripted([_listing(*full) for _ in range(3)])
    async with _client(script, max_pages=3) as client:
        with pytest.raises(FinlexResponseError, match="3 pages"):
            await client.list_versions("938/2014", Language.FIN)


# --- Fetching -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("statute_id", "language", "version", "path"),
    [
        ("938/2014", Language.FIN, "20240836", "2014/938/fin@20240836"),
        ("48/2026", Language.SWE, "", "2026/48/swe@"),
    ],
)
async def test_fetch_asks_for_one_version(
    statute_id: str, language: Language, version: str, path: str
) -> None:
    script = Scripted([_xml()])
    async with _client(script) as client:
        body = await client.fetch(statute_id, language, version)

    assert body == XML
    assert str(script.requests[0].url) == f"{CONSOLIDATED}/{path}"


@pytest.mark.parametrize(
    ("statute_id", "language", "url"),
    [
        (
            "938/2014",
            Language.FIN,
            "https://www.finlex.fi/fi/lainsaadanto/2014/938#chp_2__sec_10",
        ),
        ("48/2026", Language.SWE, "https://www.finlex.fi/sv/lagstiftning/2026/48#chp_2__sec_10"),
    ],
)
def test_the_page_is_the_statutes_page_on_finlex_fi_at_the_section(
    statute_id: str, language: Language, url: str
) -> None:
    assert page_url(statute_id, language, "chp_2__sec_10") == url


@pytest.mark.parametrize(
    ("api_url", "url"),
    [
        (
            f"{FINLEX_BASE_URL}/akn/fi/act/statute-consolidated/2002/1290/fin@20260629",
            "https://www.finlex.fi/fi/lainsaadanto/2002/1290",
        ),
        (
            f"{FINLEX_BASE_URL}/akn/fi/act/statute-consolidated/2026/48/swe@",
            "https://www.finlex.fi/sv/lagstiftning/2026/48",
        ),
    ],
)
def test_an_open_data_address_has_the_statutes_page_on_finlex_fi(api_url: str, url: str) -> None:
    assert page_url_of(api_url) == url


@pytest.mark.parametrize(
    "api_url",
    [
        "https://www.kela.fi/asumismenojen-ylarajat",
        f"{FINLEX_BASE_URL}/akn/fi/act/statute-consolidated/2002/1290/fin@20260629/extra",
        "https://example.test/opendata.finlex.fi/akn/fi/act/statute-consolidated/2002/1290/fin@",
    ],
)
def test_any_other_address_has_no_finlex_page(api_url: str) -> None:
    assert page_url_of(api_url) is None


async def test_a_gzip_answer_is_decoded() -> None:
    script = Scripted([_xml(gzip.compress(XML), **{"content-encoding": "gzip"})])
    async with _client(script) as client:
        body = await client.fetch("938/2014", Language.FIN, "20240836")

    assert body == XML
    assert "gzip" in script.requests[0].headers["accept-encoding"]


async def test_every_request_carries_the_user_agent() -> None:
    script = Scripted([_listing("2014/938/fin@20240836"), _xml()])
    async with _client(script) as client:
        await client.list_versions("938/2014", Language.FIN)
        await client.fetch("938/2014", Language.FIN, "20240836")

    assert [r.headers["user-agent"] for r in script.requests] == [USER_AGENT, USER_AGENT]


async def test_an_answer_that_is_not_xml_is_a_response_error() -> None:
    script = Scripted([httpx2.Response(200, text="<html>", headers={"content-type": "text/html"})])
    async with _client(script) as client:
        with pytest.raises(FinlexResponseError):
            await client.fetch("938/2014", Language.FIN, "20240836")


@pytest.mark.parametrize("version", ["2024083", "latest", "../2014", "20240836/main.pdf"])
async def test_a_malformed_version_is_refused_before_any_request(version: str) -> None:
    script = Scripted([])
    async with _client(script) as client:
        with pytest.raises(ValueError, match="version"):
            await client.fetch("938/2014", Language.FIN, version)

    assert script.requests == []


# --- Pacing and retries ---------------------------------------------------------------------


async def test_requests_are_paced_one_after_the_other() -> None:
    time = FakeTime()
    script = Scripted([_xml(), _xml(), _xml()])
    async with _client(script, time, pause_seconds=1.5) as client:
        await client.fetch("938/2014", Language.FIN, "20240836")
        await client.fetch("938/2014", Language.FIN, "20250001")
        time.now += 0.5  # time spent elsewhere counts towards the pause
        await client.fetch("938/2014", Language.FIN, "20250002")

    assert time.delays == [1.5, 1.0]


async def test_429_waits_as_long_as_retry_after_says() -> None:
    time = FakeTime()
    script = Scripted([_status(429, **{"retry-after": "7"}), _xml()])
    async with _client(script, time) as client:
        body = await client.fetch("938/2014", Language.FIN, "20240836")

    assert body == XML
    assert time.delays == [7.0]
    assert len(script.requests) == 2


async def test_retry_after_as_a_date_is_honoured() -> None:
    time = FakeTime()
    later = format_datetime(datetime.now(UTC) + timedelta(seconds=20), usegmt=True)
    script = Scripted([_status(503, **{"retry-after": later}), _xml()])
    async with _client(script, time) as client:
        await client.fetch("938/2014", Language.FIN, "20240836")

    assert len(time.delays) == 1
    assert 15 <= time.delays[0] <= 20


@pytest.mark.parametrize(
    "failure",
    [
        lambda: _status(500),
        lambda: _status(503),
        lambda: _status(429),
        lambda: httpx2.ConnectError("connection refused"),
        lambda: httpx2.ReadTimeout("timed out"),
    ],
)
async def test_unavailable_is_retried_with_backoff_then_raised(
    failure: Callable[[], httpx2.Response | Exception],
) -> None:
    time = FakeTime()
    script = Scripted([failure() for _ in range(5)])
    async with _client(script, time) as client:
        with pytest.raises(FinlexUnavailableError) as caught:
            await client.fetch("938/2014", Language.FIN, "20240836")

    assert len(script.requests) == 5
    assert time.delays == [1.0, 2.0, 4.0, 8.0]
    assert caught.value.attempts == 5


async def test_backoff_is_capped() -> None:
    time = FakeTime()
    script = Scripted([_status(502) for _ in range(4)])
    async with _client(script, time, max_attempts=4, max_backoff_seconds=3.0) as client:
        with pytest.raises(FinlexUnavailableError):
            await client.fetch("938/2014", Language.FIN, "20240836")

    assert time.delays == [1.0, 2.0, 3.0]


async def test_a_retry_after_beyond_the_cap_gives_up_at_once() -> None:
    time = FakeTime()
    script = Scripted([_status(429, **{"retry-after": "3600"})])
    async with _client(script, time, max_retry_after_seconds=60.0) as client:
        with pytest.raises(FinlexUnavailableError, match="3600"):
            await client.fetch("938/2014", Language.FIN, "20240836")

    assert time.delays == []


async def test_404_is_not_found_and_not_retried() -> None:
    script = Scripted([_status(404)])
    async with _client(script) as client:
        with pytest.raises(FinlexNotFoundError) as caught:
            await client.fetch("48/2026", Language.FIN, "20269999")

    assert len(script.requests) == 1
    assert "48/2026 fin@20269999" in str(caught.value)


async def test_other_4xx_fail_at_once() -> None:
    script = Scripted([_status(400)])
    async with _client(script) as client:
        with pytest.raises(FinlexRequestError) as caught:
            await client.list_versions("938/2014", Language.FIN)

    assert caught.value.status_code == 400
    assert len(script.requests) == 1


@pytest.mark.parametrize("code", [301, 302, 304])
async def test_a_redirect_is_refused_not_read_as_an_answer(code: int) -> None:
    script = Scripted([_status(code, location="https://example.invalid/")])
    async with _client(script) as client:
        with pytest.raises(FinlexRequestError) as caught:
            await client.fetch("938/2014", Language.FIN, "20240836")

    assert caught.value.status_code == code
    assert len(script.requests) == 1


async def test_a_body_that_does_not_decompress_is_a_response_error() -> None:
    # A stream, so the client decodes it while reading, as with a live answer.
    broken = httpx2.Response(
        200,
        headers={"content-type": "application/xml", "content-encoding": "gzip"},
        stream=httpx2.ByteStream(b"not gzip " + SENTINEL.encode()),
    )
    script = Scripted([broken])
    async with _client(script) as client:
        with pytest.raises(FinlexResponseError, match="could not be decoded") as caught:
            await client.fetch("938/2014", Language.FIN, "20240836")

    assert len(script.requests) == 1
    assert SENTINEL not in str(caught.value)


async def test_a_retry_after_that_is_not_a_number_or_date_falls_back_to_backoff() -> None:
    time = FakeTime()
    # Headers decode as latin-1: a superscript two is a "digit" to `str.isdigit`.
    odd = httpx2.Response(429, headers=[(b"retry-after", "\u00b2".encode("latin-1"))])
    script = Scripted([odd, _xml()])
    async with _client(script, time) as client:
        await client.fetch("938/2014", Language.FIN, "20240836")

    assert time.delays == [1.0]


@pytest.mark.parametrize("code", [400, 404, 503])
async def test_error_messages_never_quote_the_response_body(code: int) -> None:
    script = Scripted([_status(code) for _ in range(5)])
    async with _client(script) as client:
        with pytest.raises(Exception) as caught:
            await client.fetch("938/2014", Language.FIN, "20240836")

    assert SENTINEL not in str(caught.value)
    assert SENTINEL not in repr(caught.value.args)


# --- Settings -------------------------------------------------------------------------------


def test_from_settings_needs_the_user_agent() -> None:
    settings = Settings(database_url=UNUSED_DATABASE_URL, finlex_user_agent="")
    with pytest.raises(FinlexConfigMissingError, match="RAINDEER_FINLEX_USER_AGENT"):
        FinlexClient.from_settings(settings)


async def test_from_settings_uses_the_configured_user_agent() -> None:
    script = Scripted([_xml()])
    settings = Settings(database_url=UNUSED_DATABASE_URL, finlex_user_agent=USER_AGENT)
    async with FinlexClient.from_settings(
        settings, transport=httpx2.MockTransport(script)
    ) as client:
        await client.fetch("938/2014", Language.FIN, "20240836")

    assert script.requests[0].headers["user-agent"] == USER_AGENT
