"""Client for the Finlex open data API: consolidated statutes as Akoma Ntoso XML (ADR-0020).

Lists a statute's consolidated versions and fetches one version's XML. One request at a time with
a pause between them, a `User-Agent` on every request (Finlex requires one) and gzip. 429, 5xx,
timeouts and connection errors are retried with doubling backoff, honouring `Retry-After`.
Errors carry the statute, version and status, never a response body.

A version is named by its amending act (`20240836` = after 836/2024); Finlex lists the enacted
text with an empty version (`fin@`).
"""

import asyncio
import json
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from types import TracebackType
from typing import Any, Self

import httpx2
import structlog

from raindeer.config import Settings
from raindeer.domain.corpus import Language, StatuteId, statute_year_number, version_number_of

FINLEX_BASE_URL = "https://opendata.finlex.fi/finlex/avoindata/v1"
_CONSOLIDATED = "/akn/fi/act/statute-consolidated"
FINLEX_SITE_URL = "https://www.finlex.fi"
_SITE_PATH = {Language.FIN: "fi/lainsaadanto", Language.SWE: "sv/lagstiftning"}
# The listing's largest page (OpenAPI, probed 2026-10-26).
PAGE_SIZE = 10
_VERSION = re.compile(r"^(\d{8})?$")
_LISTED = re.compile(
    re.escape(_CONSOLIDATED) + r"/(\d{4})/(\d+)/(" + "|".join(Language) + r")@(\d{8})?$"
)
_API_URL = re.compile(re.escape(FINLEX_BASE_URL) + _LISTED.pattern)

logger = structlog.get_logger(__name__)

type Sleep = Callable[[float], Awaitable[None]]
type Clock = Callable[[], float]


class FinlexError(Exception):
    """A Finlex request failed."""


class FinlexConfigMissingError(FinlexError):
    """RAINDEER_FINLEX_USER_AGENT is not set, so no client can be built."""


class FinlexNotFoundError(FinlexError):
    """Finlex answered 404: no such statute or version."""


class FinlexRequestError(FinlexError):
    """Finlex refused the request (a 4xx other than 404, 408 and 429)."""

    def __init__(self, message: str, *, status_code: int) -> None:
        super().__init__(message)
        self.status_code = status_code


class FinlexUnavailableError(FinlexError):
    """Finlex kept answering 429 or 5xx, or couldn't be reached, after the retries."""

    def __init__(self, message: str, *, attempts: int) -> None:
        super().__init__(message)
        self.attempts = attempts


class FinlexResponseError(FinlexError):
    """Finlex answered 200 with something the client can't read."""


@dataclass(frozen=True)
class ListedVersion:
    """One consolidated version in the listing; `version` is "" for the enacted text."""

    language: Language
    version: str
    status: str


def version_url(statute_id: StatuteId, language: Language, version_number: str) -> str:
    """The API URL of a stored consolidated version; the enacted text, stored under the
    statute's own number, is listed as `{language}@` (task 5.10)."""
    year, number = statute_year_number(statute_id)
    version = "" if version_number == version_number_of(statute_id) else version_number
    name = f"{Language(language)}@{_check_version(version)}"
    return f"{FINLEX_BASE_URL}{_CONSOLIDATED}/{year}/{number}/{name}"


def page_url(statute_id: StatuteId, language: Language, eid: str) -> str:
    """The statute's page on finlex.fi for a person to read, at the section's `eid` (the page's
    anchors are the same Akoma Ntoso ids). finlex.fi shows only today's consolidated text: no
    address serves an earlier version (checked on the live site, task 9.6, 2026-11-20)."""
    year, number = statute_year_number(statute_id)
    return f"{FINLEX_SITE_URL}/{_SITE_PATH[Language(language)]}/{year}/{number}#{eid}"


def page_url_of(api_url: str) -> str | None:
    """The statute's page on finlex.fi for a consolidated version's API URL (a parameter's
    external source, say), with no section anchor; None for any other address (task 9.6)."""
    match = _API_URL.fullmatch(api_url)
    if match is None:
        return None
    year, number, language, _ = match.groups()
    return f"{FINLEX_SITE_URL}/{_SITE_PATH[Language(language)]}/{year}/{number}"


def _check_version(version: str) -> str:
    if _VERSION.fullmatch(version) is None:
        raise ValueError(f"not a consolidated version (yyyynnnn or empty): {version!r}")
    return version


def _retry_after_seconds(response: httpx2.Response) -> float | None:
    """`Retry-After` as seconds, from a number or an HTTP date; None when absent or unreadable."""
    value = response.headers.get("retry-after")
    if value is None:
        return None
    value = value.strip()
    # Headers decode as latin-1, and `isdigit` alone accepts digits such as "²".
    if value.isascii() and value.isdigit():
        return float(value)
    try:
        at = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if at.tzinfo is None:
        at = at.replace(tzinfo=UTC)
    return max(0.0, (at - datetime.now(UTC)).total_seconds())


class FinlexClient:
    def __init__(
        self,
        *,
        user_agent: str,
        base_url: str = FINLEX_BASE_URL,
        transport: httpx2.AsyncBaseTransport | None = None,
        timeout_seconds: float = 60.0,
        pause_seconds: float = 1.0,
        max_attempts: int = 5,
        backoff_seconds: float = 1.0,
        max_backoff_seconds: float = 30.0,
        max_retry_after_seconds: float = 60.0,
        max_pages: int = 50,
        sleep: Sleep = asyncio.sleep,
        clock: Clock = time.monotonic,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._http = httpx2.AsyncClient(
            transport=transport,
            timeout=httpx2.Timeout(timeout_seconds, connect=10.0),
            headers={"User-Agent": user_agent, "Accept-Encoding": "gzip"},
        )
        self._pause_seconds = pause_seconds
        self._max_attempts = max_attempts
        self._backoff_seconds = backoff_seconds
        self._max_backoff_seconds = max_backoff_seconds
        self._max_retry_after_seconds = max_retry_after_seconds
        self._max_pages = max_pages
        self._sleep = sleep
        self._clock = clock
        # One request at a time, also when callers run concurrently.
        self._lock = asyncio.Lock()
        self._last_request_at: float | None = None

    @classmethod
    def from_settings(
        cls, settings: Settings, *, transport: httpx2.AsyncBaseTransport | None = None
    ) -> Self:
        if settings.finlex_user_agent is None:
            raise FinlexConfigMissingError(
                "RAINDEER_FINLEX_USER_AGENT is not set (ADR-0020; see infra/compose/.env.example)"
            )
        return cls(user_agent=settings.finlex_user_agent, transport=transport)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def list_versions(self, statute_id: StatuteId, language: Language) -> list[ListedVersion]:
        """Every consolidated version Finlex lists for the statute in one language, oldest first
        (the enacted text, "", before all numbered versions)."""
        year, number = statute_year_number(statute_id)
        found: dict[str, ListedVersion] = {}
        for page in range(1, self._max_pages + 1):
            params = {
                "documentNumber": str(number),
                "startYear": str(year),
                "endYear": str(year),
                "format": "json",
                "page": str(page),
                "limit": str(PAGE_SIZE),
            }
            response = await self._get(
                f"{_CONSOLIDATED}/list", params, what=f"the listing of {statute_id}"
            )
            items = _listing_items(response, statute_id)
            for listed_year, listed_number, listed in items:
                # `documentNumber` is Finlex's filter; keep only the statute asked for.
                if (listed_year, listed_number) == (year, number) and listed.language == language:
                    found.setdefault(listed.version, listed)
            if len(items) < PAGE_SIZE:
                return [found[version] for version in sorted(found)]
        raise FinlexResponseError(
            f"the listing of {statute_id} did not end within {self._max_pages} pages"
        )

    async def fetch(self, statute_id: StatuteId, language: Language, version: str) -> bytes:
        """One consolidated version's XML, decoded from gzip."""
        year, number = statute_year_number(statute_id)
        name = f"{Language(language)}@{_check_version(version)}"
        what = f"{statute_id} {name}"
        response = await self._get(f"{_CONSOLIDATED}/{year}/{number}/{name}", None, what=what)
        if "xml" not in response.headers.get("content-type", ""):
            raise FinlexResponseError(f"{what} did not come back as XML")
        return response.content

    async def _get(self, path: str, params: dict[str, str] | None, *, what: str) -> httpx2.Response:
        async with self._lock:
            return await self._get_with_retries(path, params, what)

    async def _get_with_retries(
        self, path: str, params: dict[str, str] | None, what: str
    ) -> httpx2.Response:
        log = logger.bind(request=what)
        attempt = 0
        while True:
            attempt += 1
            await self._pause()
            retry_after: float | None = None
            try:
                response = await self._http.get(self._base_url + path, params=params)
            except httpx2.DecodingError:
                # A body that doesn't decompress won't on a retry either.
                raise FinlexResponseError(f"{what} could not be decoded") from None
            except httpx2.TransportError as error:
                reason = type(error).__name__
            else:
                status = response.status_code
                if 200 <= status < 300:
                    return response
                reason = f"status {status}"
                if status == 404:
                    raise FinlexNotFoundError(f"Finlex has no {what} (404)")
                # 3xx too: redirects aren't followed, and Finlex's API doesn't send them.
                if status < 500 and status not in (408, 429):
                    raise FinlexRequestError(f"Finlex refused {what}: {status}", status_code=status)
                retry_after = _retry_after_seconds(response)
            finally:
                self._last_request_at = self._clock()
            if attempt >= self._max_attempts:
                log.warning("finlex.unavailable", attempt=attempt, reason=reason)
                raise FinlexUnavailableError(
                    f"Finlex unavailable for {what} after {attempt} attempts: {reason}",
                    attempts=attempt,
                )
            if retry_after is not None and retry_after > self._max_retry_after_seconds:
                log.warning("finlex.unavailable", attempt=attempt, retry_after=retry_after)
                raise FinlexUnavailableError(
                    f"Finlex asked to wait {retry_after:.0f} s for {what}; giving up",
                    attempts=attempt,
                )
            backoff = min(self._backoff_seconds * 2 ** (attempt - 1), self._max_backoff_seconds)
            delay = retry_after if retry_after is not None else backoff
            log.warning("finlex.retry", attempt=attempt, reason=reason, delay_seconds=delay)
            await self._sleep(delay)

    async def _pause(self) -> None:
        if self._last_request_at is None:
            return
        remaining = self._pause_seconds - (self._clock() - self._last_request_at)
        if remaining > 0:
            await self._sleep(remaining)


def _listing_items(
    response: httpx2.Response, statute_id: StatuteId
) -> list[tuple[int, int, ListedVersion]]:
    """(year, number, version) of each listed item; a body that doesn't parse is refused."""
    unreadable = FinlexResponseError(f"the listing of {statute_id} could not be read")
    try:
        body: Any = json.loads(response.content)
    except ValueError:
        raise unreadable from None
    if not isinstance(body, list):
        raise unreadable
    items: list[tuple[int, int, ListedVersion]] = []
    for item in body:
        if not isinstance(item, dict):
            raise unreadable
        uri, status = item.get("akn_uri"), item.get("status")
        if not isinstance(uri, str) or not isinstance(status, str):
            raise unreadable
        match = _LISTED.search(uri)
        if match is None:
            raise unreadable
        listed = ListedVersion(Language(match[3]), match[4] or "", status)
        items.append((int(match[1]), int(match[2]), listed))
    return items
