"""Record-and-replay transport (ADR-0013): matching, cassette contents and the pytest guard.

Driven with plain `httpx2`; the in-process fake server is a `MockTransport` that counts requests.
"""

import gzip
import json
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx2
import pytest
from pydantic import ValidationError

from raindeer.config import Settings
from raindeer.llm.replay import (
    MAX_STORED_BODY_BYTES,
    CassetteDirectoryTransport,
    CassetteMissError,
    ReplayTransport,
    transport_from_settings,
)

BASE_URL = "http://gateway.test"
SENTINEL_KEY = "sk-SENTINEL-7f3a-replay-key"
CHAT_BODY = {"model": "test-alias", "messages": [{"role": "user", "content": "TEST: hello"}]}
EMBED_BODY = {"model": "test-embed", "input": ["TEST: one", "TEST: two"]}


@dataclass
class FakeServer:
    """Answers each path with its scripted replies in order, repeating the last one."""

    replies: dict[str, list[httpx2.Response]]
    hits: list[str] = field(default_factory=list)

    def transport(self) -> httpx2.MockTransport:
        return httpx2.MockTransport(self._handle)

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        self.hits.append(request.url.path)
        queue = self.replies[request.url.path]
        return queue.pop(0) if len(queue) > 1 else queue[0]


def _json_response(status: int, body: Any, **headers: str) -> httpx2.Response:
    return httpx2.Response(status, json=body, headers=headers)


def _server() -> FakeServer:
    return FakeServer(
        {
            "/v1/chat/completions": [
                _json_response(503, {"error": "busy"}),
                _json_response(200, {"choices": [{"message": {"content": "TEST: hei"}}]}),
            ],
            "/v1/embeddings": [
                _json_response(200, {"data": [{"index": 0, "embedding": [0.1, -0.25]}]}),
            ],
        }
    )


def _stopped_server() -> httpx2.MockTransport:
    def refuse(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("server stopped")

    return httpx2.MockTransport(refuse)


def _client(transport: httpx2.AsyncBaseTransport, **headers: str) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(transport=transport, base_url=BASE_URL, headers=headers)


def _snapshot(response: httpx2.Response) -> tuple[int, str | None, Any]:
    return response.status_code, response.headers.get("content-type"), response.json()


async def _record_calls(cassette: Path, server: FakeServer, *, reverse: bool = False) -> None:
    calls = [("/v1/chat/completions", CHAT_BODY), ("/v1/embeddings", EMBED_BODY)]
    if reverse:
        calls.reverse()
    transport = ReplayTransport("record", cassette, inner=server.transport())
    async with _client(transport, authorization=f"Bearer {SENTINEL_KEY}") as client:
        for path, body in calls:
            await client.post(path, json=body)


async def test_record_then_replay_with_the_server_stopped_gives_identical_responses(
    tmp_path: Path,
) -> None:
    cassette = tmp_path / "chat.json"
    server = _server()
    recorded = []
    async with _client(ReplayTransport("record", cassette, inner=server.transport())) as client:
        for path, body in [
            ("/v1/chat/completions", CHAT_BODY),
            ("/v1/chat/completions", CHAT_BODY),
            ("/v1/embeddings", EMBED_BODY),
        ]:
            recorded.append(_snapshot(await client.post(path, json=body)))

    replayed = []
    async with _client(ReplayTransport("replay", cassette, inner=_stopped_server())) as client:
        for path, body in [
            ("/v1/chat/completions", CHAT_BODY),
            ("/v1/chat/completions", CHAT_BODY),
            ("/v1/embeddings", EMBED_BODY),
        ]:
            replayed.append(_snapshot(await client.post(path, json=body)))

    assert len(server.hits) == 3
    assert replayed == recorded
    # The same request recorded twice replays its answers in order: the 503, then the 200.
    assert [status for status, _, _ in replayed] == [503, 200, 200]
    assert replayed[1][2] == {"choices": [{"message": {"content": "TEST: hei"}}]}
    assert replayed[2][2] == {"data": [{"index": 0, "embedding": [0.1, -0.25]}]}


async def test_a_changed_body_misses_and_names_the_cassette(tmp_path: Path) -> None:
    cassette = tmp_path / "chat.json"
    await _record_calls(cassette, _server())

    changed = {**CHAT_BODY, "temperature": 0.5}
    async with _client(ReplayTransport("replay", cassette)) as client:
        with pytest.raises(CassetteMissError) as caught:
            await client.post("/v1/chat/completions", json=changed)

    error = caught.value
    assert error.cassette == cassette
    assert str(cassette) in str(error)
    assert error.request_hash in str(error)
    assert "RAINDEER_LLM_REPLAY_MODE=record" in str(error)
    # The miss names the request by hash, never by its content.
    assert "TEST: hello" not in str(error)


async def test_changed_headers_and_key_order_still_match(tmp_path: Path) -> None:
    cassette = tmp_path / "chat.json"
    await _record_calls(cassette, _server())

    reordered = dict(reversed(list(CHAT_BODY.items())))
    transport = ReplayTransport("replay", cassette)
    async with _client(
        transport, **{"user-agent": "OtherSDK/9.9", "x-stainless-retry-count": "2"}
    ) as client:
        response = await client.post("/v1/chat/completions", json=reordered)

    assert response.status_code == 503


async def test_recording_answers_with_what_replay_will_give(tmp_path: Path) -> None:
    server = FakeServer(
        {"/v1/embeddings": [_json_response(200, {"ok": True}, **{"x-request-id": "req-1"})]}
    )
    transport = ReplayTransport("record", tmp_path / "embed.json", inner=server.transport())
    async with _client(transport) as client:
        response = await client.post("/v1/embeddings", json=EMBED_BODY)

    assert response.json() == {"ok": True}
    assert "x-request-id" not in response.headers


@pytest.mark.parametrize(
    "content",
    [
        '<<<<<<< HEAD\n{"format": 1, "interactions": []}\n',
        '{"format": 1, "interactions": [{"hash": "abc"',
        '{"format": 2, "interactions": []}',
        '{"interactions": []}',
        '{"format": 1, "interactions": [{"hash": "abc", "responses": []}]}',
    ],
)
async def test_an_unreadable_cassette_is_a_named_miss(tmp_path: Path, content: str) -> None:
    cassette = tmp_path / "broken.json"
    cassette.write_text(content, encoding="utf-8")
    async with _client(ReplayTransport("replay", cassette)) as client:
        with pytest.raises(CassetteMissError, match="unreadable cassette") as caught:
            await client.post("/v1/embeddings", json=EMBED_BODY)

    assert caught.value.cassette == cassette
    assert "RAINDEER_LLM_REPLAY_MODE=record" in str(caught.value)


async def test_the_rerecord_hint_can_be_replaced(tmp_path: Path) -> None:
    hint = "just smoke-models --record --alias raindeer-small"
    transport = ReplayTransport("replay", tmp_path / "absent.json", rerecord_hint=hint)
    async with _client(transport) as client:
        with pytest.raises(CassetteMissError) as caught:
            await client.post("/v1/embeddings", json=EMBED_BODY)

    assert hint in str(caught.value)
    assert "not found" in str(caught.value)


async def test_a_cassette_holds_no_auth_header_and_no_key(tmp_path: Path) -> None:
    cassette = tmp_path / "chat.json"
    server = FakeServer(
        {"/v1/chat/completions": [_json_response(200, {"ok": True}, **{"x-echo": SENTINEL_KEY})]}
    )
    transport = ReplayTransport("record", cassette, inner=server.transport())
    async with _client(
        transport, authorization=f"Bearer {SENTINEL_KEY}", **{"x-api-key": SENTINEL_KEY}
    ) as client:
        await client.post("/v1/chat/completions", json=CHAT_BODY)

    text = cassette.read_text(encoding="utf-8")
    assert SENTINEL_KEY not in text
    assert "authorization" not in text.lower()


async def test_recording_the_same_calls_twice_gives_byte_identical_files(tmp_path: Path) -> None:
    first, second, reordered = tmp_path / "a.json", tmp_path / "b.json", tmp_path / "c.json"
    await _record_calls(first, _server())
    await _record_calls(second, _server())
    await _record_calls(reordered, _server(), reverse=True)

    assert first.read_bytes() == second.read_bytes()
    assert first.read_bytes() == reordered.read_bytes()
    assert first.read_bytes().endswith(b"\n")


async def test_a_gzip_cassette_records_and_replays(tmp_path: Path) -> None:
    cassette = tmp_path / "embed.json.gz"
    plain = tmp_path / "embed.json"
    await _record_calls(cassette, _server())
    await _record_calls(plain, _server())

    # The same JSON, compressed; no timestamp in the gzip header, so recordings are identical.
    assert gzip.decompress(cassette.read_bytes()) == plain.read_bytes()
    first = cassette.read_bytes()
    await _record_calls(cassette, _server())
    assert cassette.read_bytes() == first

    async with _client(ReplayTransport("replay", cassette, inner=_stopped_server())) as client:
        response = await client.post("/v1/embeddings", json=EMBED_BODY)
    assert response.json() == {"data": [{"index": 0, "embedding": [0.1, -0.25]}]}


async def test_an_unreadable_gzip_cassette_is_a_named_miss(tmp_path: Path) -> None:
    cassette = tmp_path / "broken.json.gz"
    cassette.write_bytes(b"not gzip")

    async with _client(ReplayTransport("replay", cassette)) as client:
        with pytest.raises(CassetteMissError, match="unreadable cassette"):
            await client.post("/v1/embeddings", json=EMBED_BODY)


async def test_a_large_body_is_stored_as_its_hash_and_still_replays(tmp_path: Path) -> None:
    cassette = tmp_path / "long.json"
    filler = "TEST filler " * (MAX_STORED_BODY_BYTES // 10)
    body = {"model": "test-alias", "messages": [{"role": "user", "content": filler}]}
    server = FakeServer({"/v1/chat/completions": [_json_response(200, {"ok": True})]})
    async with _client(ReplayTransport("record", cassette, inner=server.transport())) as client:
        await client.post("/v1/chat/completions", json=body)

    stored = json.loads(cassette.read_text(encoding="utf-8"))
    (interaction,) = stored["interactions"]
    assert "body" not in interaction
    assert len(interaction["body_sha256"]) == 64
    assert filler not in cassette.read_text(encoding="utf-8")

    async with _client(ReplayTransport("replay", cassette)) as client:
        assert (await client.post("/v1/chat/completions", json=body)).json() == {"ok": True}
        with pytest.raises(CassetteMissError):
            changed = {**body, "messages": [{"role": "user", "content": filler + "!"}]}
            await client.post("/v1/chat/completions", json=changed)


async def test_replay_never_asks_a_server_that_would_answer(tmp_path: Path) -> None:
    server = _server()
    transport = ReplayTransport("replay", tmp_path / "absent.json", inner=server.transport())
    async with _client(transport) as client:
        with pytest.raises(CassetteMissError):
            await client.post("/v1/embeddings", json=EMBED_BODY)

    assert server.hits == []


async def test_live_mode_passes_requests_through(tmp_path: Path) -> None:
    server = _server()
    async with _client(ReplayTransport("live", None, inner=server.transport())) as client:
        response = await client.post("/v1/embeddings", json=EMBED_BODY)

    assert response.status_code == 200
    assert server.hits == ["/v1/embeddings"]
    assert not any(tmp_path.iterdir())


def test_record_and_replay_need_a_cassette() -> None:
    with pytest.raises(ValueError, match="cassette"):
        ReplayTransport("replay", None)
    with pytest.raises(ValueError, match="cassette"):
        ReplayTransport("record", None)


# --- A directory of cassettes (ADR-0027) ------------------------------------------------


async def _record_embedding(cassette: Path, body: dict[str, Any]) -> None:
    async with _client(ReplayTransport("record", cassette, inner=_server().transport())) as client:
        await client.post("/v1/embeddings", json=body)


async def test_a_cassette_directory_answers_from_every_cassette_under_it(tmp_path: Path) -> None:
    other = {**EMBED_BODY, "input": ["TEST: three"]}
    await _record_embedding(tmp_path / "one.json", EMBED_BODY)
    await _record_embedding(tmp_path / "stage" / "two.json.gz", other)
    # Kept with the cassettes in evals/fixtures/llm/intake, but not cassettes.
    (tmp_path / "outcomes.json").write_text('{"format": 1, "outcomes": {}}')

    async with _client(CassetteDirectoryTransport(tmp_path)) as client:
        for body in (EMBED_BODY, other):
            assert (await client.post("/v1/embeddings", json=body)).status_code == 200


async def test_a_request_no_cassette_recorded_fails_as_an_unreachable_gateway(
    tmp_path: Path,
) -> None:
    await _record_embedding(tmp_path / "one.json", EMBED_BODY)

    async with _client(CassetteDirectoryTransport(tmp_path)) as client:
        with pytest.raises(httpx2.ConnectError):
            await client.post("/v1/chat/completions", json=CHAT_BODY)


def test_a_directory_without_cassettes_is_refused(tmp_path: Path) -> None:
    (tmp_path / "pages.json").write_text("[]")
    with pytest.raises(ValueError, match="no cassettes"):
        CassetteDirectoryTransport(tmp_path)


async def test_several_directories_answer_together(tmp_path: Path) -> None:
    # The demo replays the intake's cassettes and the agents' (ADR-0027, amendment 2026-11-08).
    other = {**EMBED_BODY, "input": ["TEST: three"]}
    await _record_embedding(tmp_path / "intake" / "one.json", EMBED_BODY)
    await _record_embedding(tmp_path / "demo" / "api.json", other)

    transport = CassetteDirectoryTransport(tmp_path / "intake", tmp_path / "demo")
    async with _client(transport) as client:
        for body in (EMBED_BODY, other):
            assert (await client.post("/v1/embeddings", json=body)).status_code == 200


async def test_a_directory_not_yet_recorded_beside_one_with_cassettes(tmp_path: Path) -> None:
    # The demo directory before its first recording holds only its README.
    await _record_embedding(tmp_path / "intake" / "one.json", EMBED_BODY)
    (tmp_path / "demo").mkdir()
    (tmp_path / "demo" / "README.md").write_text("TEST")

    transport = CassetteDirectoryTransport(tmp_path / "intake", tmp_path / "demo")
    async with _client(transport) as client:
        assert (await client.post("/v1/embeddings", json=EMBED_BODY)).status_code == 200


def test_a_missing_directory_is_refused(tmp_path: Path) -> None:
    # A mistyped path would otherwise miss every request without saying why.
    with pytest.raises(ValueError, match="not a directory"):
        CassetteDirectoryTransport(tmp_path / "missing")


# --- Settings and the pytest guard -------------------------------------------------------

DATABASE_URL = "postgresql://user@localhost/raindeer_test"


def test_pytest_runs_in_replay_mode(tmp_path: Path) -> None:
    settings = Settings(database_url=DATABASE_URL)  # type: ignore[arg-type]
    assert settings.llm_replay_mode == "replay"
    assert transport_from_settings(settings, tmp_path / "x.json").mode == "replay"


def test_the_mode_defaults_to_live_and_rejects_unknown_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("RAINDEER_LLM_REPLAY_MODE")
    assert Settings(database_url=DATABASE_URL).llm_replay_mode == "live"  # type: ignore[arg-type]

    monkeypatch.setenv("RAINDEER_LLM_REPLAY_MODE", "fake")
    with pytest.raises(ValidationError):
        Settings(database_url=DATABASE_URL)  # type: ignore[arg-type]


@pytest.fixture
def local_server() -> Iterator[tuple[str, list[str]]]:
    """A real HTTP server on loopback that answers every GET and records its paths."""
    hits: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            hits.append(self.path)
            self.send_response(200)
            self.send_header("content-length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, format: str, *args: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}", hits
    finally:
        server.shutdown()
        server.server_close()


async def test_under_pytest_a_network_request_fails_even_when_a_server_answers(
    local_server: tuple[str, list[str]],
) -> None:
    url, hits = local_server
    async with httpx2.AsyncClient() as client:
        with pytest.raises(pytest.fail.Exception, match="cassette"):
            await client.get(f"{url}/v1/models")

    with httpx2.Client() as client, pytest.raises(pytest.fail.Exception, match="cassette"):
        client.get(f"{url}/v1/models")

    assert hits == []
