"""Each extraction model works as a structured-output schema in the client (as in 2.2)."""

from pathlib import Path

import pytest
from llm_support import CTX, ScriptedGateway, chat_response, make_client

from raindeer.domain.extraction import EXTRACTION_MODELS
from raindeer.domain.kinds import DocumentType
from raindeer.llm.aliases import Alias
from raindeer.llm.types import Message

SAMPLES = Path(__file__).resolve().parents[1] / "intake" / "samples"
MESSAGES = [Message("system", "Extract the fields."), Message("user", "TEST document text")]


@pytest.mark.parametrize("document_type", sorted(EXTRACTION_MODELS))
async def test_the_model_schema_is_sent_and_the_answer_parses(
    document_type: DocumentType,
) -> None:
    model = EXTRACTION_MODELS[document_type]
    answer = (SAMPLES / f"{document_type}.json").read_text(encoding="utf-8")
    gateway = ScriptedGateway([chat_response(answer)])
    async with make_client(gateway) as client:
        result = await client.structured(Alias.EXTRACT, MESSAGES, model, CTX)

    assert result.output == model.model_validate_json(answer)
    assert result.attempts == 1
    response_format = gateway.requests[0].body["response_format"]
    assert response_format["type"] == "json_schema"
    assert response_format["json_schema"]["schema"] == model.model_json_schema()


@pytest.mark.parametrize("document_type", sorted(EXTRACTION_MODELS))
def test_the_schema_forbids_extra_keys_and_requires_every_field(
    document_type: DocumentType,
) -> None:
    # The model must answer every field and can't add any. Not sent with `strict: true`
    # (client.py); a strict provider would also need Money's defaulted `currency` required.
    schema = EXTRACTION_MODELS[document_type].model_json_schema()
    objects = [schema, *schema.get("$defs", {}).values()]
    for definition in objects:
        if definition.get("type") != "object":
            continue
        assert definition.get("additionalProperties") is False, definition.get("title")
        optional = {"currency"} if definition.get("title") == "Money" else set()
        expected = set(definition["properties"]) - optional
        assert set(definition.get("required", [])) == expected, definition
