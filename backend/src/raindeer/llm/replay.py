"""Record-and-replay transport for model gateway calls (ADR-0013, amendment 2026-10-03).

An `httpx2` transport with three modes: `live` passes requests through, `record` passes them
through and writes each request and response to a cassette, `replay` answers only from the
cassette. Requests match on method, path and canonical JSON body; headers are ignored and never
stored, so cassettes hold no `Authorization` header or key. Cassettes are deterministic JSON:
interactions sorted by request hash, no timestamps. A cassette named `*.json.gz` is the same JSON
gzip-compressed, for the large corpus embedding cassettes (ADR-0021).

`CassetteDirectoryTransport` answers from every cassette in its directories, for the demo
(`RAINDEER_LLM_CASSETTES` and `RAINDEER_LLM_AGENT_CASSETTES`, ADR-0027).
"""

import asyncio
import gzip
import hashlib
import json
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import httpx2
import structlog

from raindeer.config import LlmReplayMode, Settings

# Request bodies above this size (images, long-context fillers) are stored as their hash only.
MAX_STORED_BODY_BYTES = 64 * 1024
DEFAULT_RERECORD_HINT = "rerun against a live gateway with RAINDEER_LLM_REPLAY_MODE=record"
_FORMAT_VERSION = 1

logger = structlog.get_logger(__name__)


class CassetteMissError(Exception):
    """A request the cassette has no answer for. Names the request by hash, never by content.

    Not an `httpx2.RequestError` (nor a `ValueError`): the SDK would turn that into a connection
    error and the client into a retried `ModelUnavailableError`, hiding the cassette's name.
    """

    def __init__(
        self, cassette: Path, request_hash: str, *, method: str, path: str, reason: str, hint: str
    ) -> None:
        super().__init__(
            f"{cassette}: {reason} for {method} {path} (request hash {request_hash}). "
            f"To re-record: {hint}"
        )
        self.cassette = cassette
        self.request_hash = request_hash


class ReplayTransport(httpx2.AsyncBaseTransport):
    """Live, record or replay; `inner` sends the requests (default: a real HTTP transport).

    Replay never creates or calls `inner`. A request recorded more than once (a 503, then the
    retry's 200) replays its answers in order and repeats the last one after that. Recording
    rewrites the whole cassette, so one transport records one cassette at a time. The query
    string isn't matched: the gateway routes the client calls don't use one.
    """

    def __init__(
        self,
        mode: LlmReplayMode,
        cassette: Path | None,
        *,
        inner: httpx2.AsyncBaseTransport | None = None,
        rerecord_hint: str = DEFAULT_RERECORD_HINT,
    ) -> None:
        if mode != "live" and cassette is None:
            raise ValueError(f"{mode} mode needs a cassette path")
        self.mode = mode
        self.cassette = cassette
        self._rerecord_hint = rerecord_hint
        self._inner = inner
        if self._inner is None and mode != "replay":
            self._inner = httpx2.AsyncHTTPTransport()
        # Record mode starts an empty cassette; replay loads it on the first request.
        self._interactions: dict[str, dict[str, Any]] | None = {} if mode == "record" else None
        self._served: dict[str, int] = {}
        self._lock = asyncio.Lock()

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        if self.mode == "live":
            return await self._send(request)
        body = await request.aread()
        key, stored_body = _request_key(request.method, request.url.path, body)
        if self.mode == "record":
            return await self._record(request, key, stored_body)
        return self._replay(request, key)

    async def aclose(self) -> None:
        if self._inner is not None:
            await self._inner.aclose()

    async def _send(self, request: httpx2.Request) -> httpx2.Response:
        assert self._inner is not None  # only replay mode has none
        return await self._inner.handle_async_request(request)

    async def _record(
        self, request: httpx2.Request, key: str, stored_body: dict[str, Any]
    ) -> httpx2.Response:
        response = await self._send(request)
        try:
            await response.aread()
        finally:
            await response.aclose()
        stored = _stored_response(response)
        async with self._lock:
            assert self._interactions is not None and self.cassette is not None
            entry = self._interactions.setdefault(
                key,
                {"hash": key, "method": request.method, "path": request.url.path, **stored_body},
            )
            entry.setdefault("responses", []).append(stored)
            _write_cassette(self.cassette, self._interactions)
        # Answered from the stored form, so a recording run sees what a replay will.
        return _rebuilt_response(stored)

    def _replay(self, request: httpx2.Request, key: str) -> httpx2.Response:
        assert self.cassette is not None
        if self._interactions is None:
            if not self.cassette.is_file():
                raise self._miss(request, key, "cassette file not found")
            try:
                self._interactions = _read_cassette(self.cassette)
            except (ValueError, KeyError, TypeError, OSError, EOFError):
                # Not passed on as a ValueError: the client would report that as an unexpected
                # model answer, without the cassette's name.
                raise self._miss(request, key, "unreadable cassette") from None
        entry = self._interactions.get(key)
        if entry is None:
            raise self._miss(request, key, "no recorded answer")
        responses: list[dict[str, Any]] = entry["responses"]
        served = self._served.get(key, 0)
        self._served[key] = served + 1
        return _rebuilt_response(responses[min(served, len(responses) - 1)])

    def _miss(self, request: httpx2.Request, key: str, reason: str) -> CassetteMissError:
        assert self.cassette is not None
        return CassetteMissError(
            self.cassette,
            key,
            method=request.method,
            path=request.url.path,
            reason=reason,
            hint=self._rerecord_hint,
        )


class MultiCassetteTransport(httpx2.AsyncBaseTransport):
    """Answers each model request from the first of several cassettes that recorded it: intake's
    OCR, classification and extraction were recorded one stage and document per cassette."""

    def __init__(self, cassettes: Sequence[Path]) -> None:
        self._transports = [ReplayTransport("replay", path) for path in cassettes]

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        miss: CassetteMissError | None = None
        for transport in self._transports:
            try:
                return await transport.handle_async_request(request)
            except CassetteMissError as error:
                miss = error
        assert miss is not None, "no cassettes given"
        raise miss


class CassetteDirectoryTransport(MultiCassetteTransport):
    """Every cassette under the `directories` (ADR-0027): the demo replays intake's and the
    agents'. One of them may hold none yet (the agents' before their first recording). A request
    none recorded fails as a gateway that can't be reached: the client reports the model
    unavailable, and intake fails the document as in an outage."""

    def __init__(self, *directories: Path) -> None:
        cassettes: list[Path] = []
        for directory in directories:
            if not directory.is_dir():
                raise ValueError(f"{directory} is not a directory")
            cassettes += sorted(path for path in directory.rglob("*.json*") if _is_cassette(path))
        if not cassettes:
            raise ValueError(f"no cassettes in {', '.join(map(str, directories))}")
        super().__init__(cassettes)

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        try:
            return await super().handle_async_request(request)
        except CassetteMissError as error:
            logger.warning("llm.cassette_miss", path=request.url.path, hash=error.request_hash)
            raise httpx2.ConnectError("no recorded answer", request=request) from None


def transport_from_settings(
    settings: Settings,
    cassette: Path | None,
    *,
    inner: httpx2.AsyncBaseTransport | None = None,
    rerecord_hint: str = DEFAULT_RERECORD_HINT,
) -> ReplayTransport:
    """The transport for `RAINDEER_LLM_REPLAY_MODE` (live unless set)."""
    return ReplayTransport(
        settings.llm_replay_mode, cassette, inner=inner, rerecord_hint=rerecord_hint
    )


def _canonical_json(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _request_key(method: str, path: str, body: bytes) -> tuple[str, dict[str, Any]]:
    """The request hash, and the body as the cassette stores it.

    A JSON body is hashed in canonical form, so key order and whitespace don't matter; it is
    stored as JSON up to the size limit and as its hash above it. Other bodies are stored and
    matched by the hash of their bytes.
    """
    stored: dict[str, Any]
    if not body:
        canonical, stored = b"", {"body": None}
    else:
        try:
            parsed = json.loads(body)
        except ValueError:
            canonical = b"raw:" + _sha256(body).encode()
            stored = {"body_sha256": _sha256(body)}
        else:
            canonical = _canonical_json(parsed)
            if len(canonical) <= MAX_STORED_BODY_BYTES:
                stored = {"body": parsed}
            else:
                stored = {"body_sha256": _sha256(canonical)}
    key = _sha256(method.encode() + b"\n" + path.encode() + b"\n" + canonical)
    return key, stored


def _stored_response(response: httpx2.Response) -> dict[str, Any]:
    # Only the content type survives: other headers may echo keys or vary per call, and the body
    # is stored decoded, so `content-encoding` would be wrong on replay.
    content_type = response.headers.get("content-type")
    stored: dict[str, Any] = {"status": response.status_code, "content_type": content_type}
    if content_type is not None and "json" in content_type:
        try:
            stored["json"] = json.loads(response.content)
            return stored
        except ValueError:
            pass  # a malformed JSON answer is kept as text, so replay reproduces it
    try:
        stored["text"] = response.content.decode("utf-8")
    except UnicodeDecodeError:
        # Not a ValueError: the client would report that as an unexpected model answer.
        raise RuntimeError(f"cannot record a binary response ({content_type})") from None
    return stored


def _rebuilt_response(stored: dict[str, Any]) -> httpx2.Response:
    headers = {} if stored["content_type"] is None else {"content-type": stored["content_type"]}
    if "json" in stored:
        content = json.dumps(stored["json"], ensure_ascii=False).encode()
    else:
        content = stored["text"].encode()
    return httpx2.Response(stored["status"], headers=headers, content=content)


def _is_gzip(path: Path) -> bool:
    return path.name.endswith(".json.gz")


def _is_cassette(path: Path) -> bool:
    """A cassette file, not another JSON file kept with them (outcomes, page lists)."""
    if not (path.name.endswith(".json") or _is_gzip(path)):
        return False
    try:
        _read_cassette(path)
    except (ValueError, KeyError, TypeError, OSError, EOFError):
        return False
    return True


def _read_cassette(path: Path) -> dict[str, dict[str, Any]]:
    raw = gzip.decompress(path.read_bytes()) if _is_gzip(path) else path.read_bytes()
    data = json.loads(raw.decode("utf-8"))
    if data["format"] != _FORMAT_VERSION:
        raise ValueError(f"unknown cassette format {data['format']!r}")
    interactions = {entry["hash"]: entry for entry in data["interactions"]}
    if not all(entry["responses"] for entry in interactions.values()):
        raise ValueError("an interaction without responses")
    return interactions


def _write_cassette(path: Path, interactions: dict[str, dict[str, Any]]) -> None:
    data = {
        "format": _FORMAT_VERSION,
        "interactions": [interactions[key] for key in sorted(interactions)],
    }
    content = (json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()
    if _is_gzip(path):
        # mtime 0: the same interactions give the same bytes.
        content = gzip.compress(content, mtime=0)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Written whole and renamed, so an interrupted recording never leaves half a cassette.
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(content)
    os.replace(temporary, path)
