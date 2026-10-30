"""OCR providers (task 3.7): hosted OCR and vision transcription over a fake gateway."""

import base64
import json
from collections.abc import Callable
from typing import Any

import httpx2
import pytest
from pydantic import SecretStr

from raindeer.config import Settings
from raindeer.intake.ocr import (
    HostedOcr,
    OcrProvider,
    TranscriptionCutOffError,
    VisionTranscription,
    ocr_provider,
    ocr_provider_from_settings,
)
from raindeer.intake.parsing import PageImage
from raindeer.llm.aliases import RECORDED_EXTERNAL_ALIASES, Alias
from raindeer.llm.client import LlmClient
from raindeer.llm.errors import ModelUnavailableError
from raindeer.prompts.registry import load

PAGE_0 = PageImage(0, b"TEST png page 0")
PAGE_2 = PageImage(2, b"TEST png page 2")

Handler = Callable[[dict[str, Any]], httpx2.Response]


class Gateway:
    """Answers each request with `handler`; keeps the request bodies."""

    def __init__(self, handler: Handler) -> None:
        self.handler = handler
        self.requests: list[tuple[str, dict[str, Any]]] = []

    def client(self) -> LlmClient:
        return LlmClient(
            base_url="http://gateway.test",
            api_key=SecretStr("sk-test-key-not-a-secret"),
            transport=httpx2.MockTransport(self._handle),
            max_retries=0,
            external_aliases=RECORDED_EXTERNAL_ALIASES,
        )

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        self.requests.append((request.url.path, body))
        return self.handler(body)


def _ocr_answer(*markdowns: str) -> httpx2.Response:
    pages = [
        {"index": i, "markdown": text, "images": [], "dimensions": None}
        for i, text in enumerate(markdowns)
    ]
    return httpx2.Response(200, json={"pages": pages, "model": "test-ocr", "usage_info": None})


def _chat_answer(text: str | None, finish_reason: str = "stop") -> httpx2.Response:
    message = {"role": "assistant", "content": text}
    choice = {"index": 0, "message": message, "finish_reason": finish_reason}
    return httpx2.Response(
        200,
        json={
            "id": "chatcmpl-test",
            "object": "chat.completion",
            "created": 1_790_000_000,
            "model": "test-vision",
            "choices": [choice],
        },
    )


def _decoded(url: str) -> bytes:
    prefix = "data:image/png;base64,"
    assert url.startswith(prefix)
    return base64.b64decode(url.removeprefix(prefix))


# --- Hosted OCR ---


async def test_hosted_ocr_sends_one_request_per_page_in_order() -> None:
    gateway = Gateway(
        lambda body: _ocr_answer(f"TEST text of {_decoded(body['document']['image_url'])!r}")
    )
    async with gateway.client() as client:
        texts = await HostedOcr(client).transcribe([PAGE_2, PAGE_0])

    assert texts == ["TEST text of b'TEST png page 2'", "TEST text of b'TEST png page 0'"]
    assert [path for path, _ in gateway.requests] == ["/v1/ocr", "/v1/ocr"]
    for _, body in gateway.requests:
        assert body["model"] == Alias.OCR.value
        assert body["include_image_base64"] is False
        assert body["document"]["type"] == "image_url"


async def test_hosted_ocr_joins_the_pages_of_one_answer() -> None:
    gateway = Gateway(lambda body: _ocr_answer("TEST first", "TEST second"))
    async with gateway.client() as client:
        texts = await HostedOcr(client).transcribe([PAGE_0])

    assert texts == ["TEST first\n\nTEST second"]


async def test_no_pages_means_no_requests() -> None:
    gateway = Gateway(lambda body: _ocr_answer("unused"))
    async with gateway.client() as client:
        assert await HostedOcr(client).transcribe([]) == []
        assert await VisionTranscription(client).transcribe([]) == []

    assert gateway.requests == []


# --- Vision transcription ---


async def test_vision_sends_the_prompt_and_the_page_image() -> None:
    gateway = Gateway(lambda body: _chat_answer("  TEST transcribed page\n"))
    async with gateway.client() as client:
        texts = await VisionTranscription(client).transcribe([PAGE_0, PAGE_2])

    assert texts == ["TEST transcribed page", "TEST transcribed page"]
    prompt = load("transcribe_page", "v1")
    assert prompt.alias is Alias.VISION
    system, user = prompt.render()
    for (path, body), page in zip(gateway.requests, (PAGE_0, PAGE_2), strict=True):
        assert path == "/v1/chat/completions"
        assert body["model"] == Alias.VISION.value
        first, second = body["messages"]
        assert first == {"role": "system", "content": system.content}
        assert second["role"] == "user"
        text_part, image_part = second["content"]
        assert text_part == {"type": "text", "text": user.content}
        assert _decoded(image_part["image_url"]["url"]) == page.data


async def test_an_empty_vision_answer_is_empty_text() -> None:
    gateway = Gateway(lambda body: _chat_answer(None))
    async with gateway.client() as client:
        assert await VisionTranscription(client).transcribe([PAGE_0]) == [""]


async def test_a_page_cut_off_at_the_output_limit_fails_the_call() -> None:
    def answer(body: dict[str, Any]) -> httpx2.Response:
        page = _decoded(body["messages"][1]["content"][1]["image_url"]["url"])
        return _chat_answer("TEST half a pa", "length" if page == PAGE_2.data else "stop")

    gateway = Gateway(answer)
    async with gateway.client() as client:
        with pytest.raises(TranscriptionCutOffError) as raised:
            await VisionTranscription(client).transcribe([PAGE_0, PAGE_2])

    assert raised.value.page == 2
    assert "TEST" not in str(raised.value)


@pytest.mark.parametrize("provider", [HostedOcr, VisionTranscription])
async def test_an_unavailable_model_is_raised(provider: Callable[[LlmClient], OcrProvider]) -> None:
    gateway = Gateway(lambda body: httpx2.Response(503, json={"error": "TEST down"}))
    async with gateway.client() as client:
        with pytest.raises(ModelUnavailableError):
            await provider(client).transcribe([PAGE_0])


# --- Choosing a provider ---


async def test_the_setting_chooses_the_provider() -> None:
    gateway = Gateway(lambda body: _ocr_answer("unused"))
    async with gateway.client() as client:
        assert isinstance(ocr_provider("hosted", client), HostedOcr)
        assert isinstance(ocr_provider("vision", client), VisionTranscription)
        settings = Settings(database_url="postgresql://test", intake_ocr="vision")  # type: ignore[arg-type]
        assert isinstance(ocr_provider_from_settings(settings, client), VisionTranscription)


def test_hosted_is_the_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RAINDEER_INTAKE_OCR", raising=False)
    assert Settings(database_url="postgresql://test").intake_ocr == "hosted"  # type: ignore[arg-type]


def test_an_unknown_provider_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RAINDEER_INTAKE_OCR", "tesseract")
    with pytest.raises(ValueError, match="intake_ocr"):
        Settings(database_url="postgresql://test")  # type: ignore[arg-type]
