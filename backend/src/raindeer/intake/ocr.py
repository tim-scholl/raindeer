"""OCR for image pages (ADR-0015): page images in, one text per page out.

Two providers behind one protocol, chosen by `RAINDEER_INTAKE_OCR`:
- `HostedOcr`: `LlmClient.ocr` on `Alias.OCR` (a hosted OCR model, an approved external route
  for any data, ADR-0017), one request per page;
- `VisionTranscription`: `Alias.VISION` transcribes each page with the prompt `transcribe_page`.

Pages go one at a time, in the order given: the local vision model is GPU bound, and a failed
page fails the call (`ModelUnavailableError` and the client's other errors pass through). A
transcription cut off at the model's output limit fails it too: the missing text would read as
a page that doesn't hold the values.
"""

from collections.abc import Sequence
from dataclasses import replace
from typing import Final, Protocol

from raindeer.config import IntakeOcr, Settings
from raindeer.intake.parsing import PageImage
from raindeer.llm.aliases import Alias
from raindeer.llm.client import LlmClient
from raindeer.llm.types import CallContext
from raindeer.prompts.registry import Prompt, load

# Hosted OCR takes no prompt; the version names the request's shape in traces (ADR-0014).
HOSTED_OCR_CONTEXT: Final = ("hosted_ocr", "v1")
TRANSCRIBE_PROMPT: Final = ("transcribe_page", "v1")


class TranscriptionCutOffError(Exception):
    """The vision model stopped at its output limit before the end of a page."""

    def __init__(self, page: int) -> None:
        super().__init__(f"the transcription of page {page} was cut off at the output limit")
        self.page = page


class OcrProvider(Protocol):
    name: IntakeOcr

    async def transcribe(
        self, pages: Sequence[PageImage], *, correlation_id: str | None = None
    ) -> list[str]:
        """The text of each page, in the order of `pages`."""
        ...


class HostedOcr:
    name: IntakeOcr = "hosted"

    def __init__(self, client: LlmClient) -> None:
        self._client = client

    async def transcribe(
        self, pages: Sequence[PageImage], *, correlation_id: str | None = None
    ) -> list[str]:
        ctx = CallContext(*HOSTED_OCR_CONTEXT, correlation_id=correlation_id)
        texts = []
        for page in pages:
            result = await self._client.ocr(Alias.OCR, page.part(), ctx)
            # One image is one page, but the answer is a page list; keep anything it returns.
            texts.append("\n\n".join(ocr_page.markdown for ocr_page in result.pages))
        return texts


class VisionTranscription:
    name: IntakeOcr = "vision"

    def __init__(self, client: LlmClient, prompt: Prompt | None = None) -> None:
        self._client = client
        self._prompt = prompt or load(*TRANSCRIBE_PROMPT)

    async def transcribe(
        self, pages: Sequence[PageImage], *, correlation_id: str | None = None
    ) -> list[str]:
        ctx = self._prompt.context(correlation_id)
        system, user = self._prompt.render()
        texts = []
        for page in pages:
            messages = [system, replace(user, images=(page.part(),))]
            result = await self._client.chat(self._prompt.alias, messages, ctx)
            if result.finish_reason == "length":
                raise TranscriptionCutOffError(page.index)
            texts.append((result.text or "").strip())
        return texts


def ocr_provider(name: IntakeOcr, client: LlmClient) -> OcrProvider:
    if name == "hosted":
        return HostedOcr(client)
    return VisionTranscription(client)


def ocr_provider_from_settings(settings: Settings, client: LlmClient) -> OcrProvider:
    return ocr_provider(settings.intake_ocr, client)
