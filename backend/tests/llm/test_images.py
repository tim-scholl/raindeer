"""Image input on user messages (task 2.6): sent as `image_url` data URIs next to the text."""

import base64

import pytest
from llm_support import CTX, ScriptedGateway, chat_response, make_client
from pydantic import BaseModel

from raindeer.llm.aliases import Alias
from raindeer.llm.types import ImageMediaType, ImagePart, Message

IMAGE_BYTES = b"TEST image bytes SENTINEL-img-7a2c"


class Answer(BaseModel):
    text: str


def _decoded(url: str, media_type: str) -> bytes:
    prefix = f"data:{media_type};base64,"
    assert url.startswith(prefix)
    return base64.b64decode(url.removeprefix(prefix))


@pytest.mark.parametrize("media_type", ["image/png", "image/jpeg"])
async def test_chat_sends_the_text_then_the_image_as_a_data_uri(
    media_type: ImageMediaType,
) -> None:
    gateway = ScriptedGateway([chat_response("TEST answer")])
    message = Message("user", "TEST read the page", images=(ImagePart(media_type, IMAGE_BYTES),))
    async with make_client(gateway) as client:
        await client.chat(Alias.VISION, [Message("system", "TEST system"), message], CTX)

    (request,) = gateway.requests
    system, user = request.body["messages"]
    assert system == {"role": "system", "content": "TEST system"}
    text_part, image_part = user["content"]
    assert user["role"] == "user"
    assert text_part == {"type": "text", "text": "TEST read the page"}
    assert image_part["type"] == "image_url"
    assert _decoded(image_part["image_url"]["url"], media_type) == IMAGE_BYTES


async def test_several_images_follow_the_text_in_order() -> None:
    gateway = ScriptedGateway([chat_response("TEST answer")])
    images = (ImagePart("image/png", b"TEST first"), ImagePart("image/jpeg", b"TEST second"))
    async with make_client(gateway) as client:
        await client.chat(Alias.VISION, [Message("user", "TEST pages", images=images)], CTX)

    (user,) = gateway.requests[0].body["messages"]
    parts = user["content"]
    assert [part["type"] for part in parts] == ["text", "image_url", "image_url"]
    assert _decoded(parts[1]["image_url"]["url"], "image/png") == b"TEST first"
    assert _decoded(parts[2]["image_url"]["url"], "image/jpeg") == b"TEST second"


async def test_a_text_only_request_is_sent_as_before() -> None:
    # The same JSON body the client sent before images existed, so recorded cassettes still match
    # (they hash the canonical JSON).
    gateway = ScriptedGateway([chat_response("TEST answer")])
    async with make_client(gateway) as client:
        await client.chat(
            Alias.EXPLAIN, [Message("system", "TEST system"), Message("user", "TEST hello")], CTX
        )

    assert gateway.requests[0].body == {
        "messages": [
            {"role": "system", "content": "TEST system"},
            {"role": "user", "content": "TEST hello"},
        ],
        "model": Alias.EXPLAIN.value,
    }


async def test_structured_sends_the_image_again_with_the_correction() -> None:
    gateway = ScriptedGateway([chat_response("not json"), chat_response('{"text": "TEST read"}')])
    message = Message("user", "TEST read the page", images=(ImagePart("image/png", IMAGE_BYTES),))
    async with make_client(gateway) as client:
        result = await client.structured(Alias.VISION, [message], Answer, CTX)

    assert result.repaired
    first, second = (r.body["messages"] for r in gateway.requests)
    assert first[0] == second[0]
    assert _decoded(second[0]["content"][1]["image_url"]["url"], "image/png") == IMAGE_BYTES
    assert [m["role"] for m in second] == ["user", "assistant", "user"]


@pytest.mark.parametrize("role", ["system", "assistant"])
def test_images_go_with_user_messages_only(role: str) -> None:
    with pytest.raises(ValueError, match="user message"):
        Message(role, "TEST", images=(ImagePart("image/png", IMAGE_BYTES),))  # type: ignore[arg-type]


def test_reprs_leave_out_the_image_bytes() -> None:
    image = ImagePart("image/png", IMAGE_BYTES)
    message = Message("user", "TEST text", images=(image,))

    for shown in (repr(image), repr(message)):
        assert "SENTINEL-img-7a2c" not in shown
        assert "image/png" in shown
