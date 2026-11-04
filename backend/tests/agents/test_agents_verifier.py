"""The verifier against a scripted judge (ADR-0024, task 7.11): a claim refused by a code check
never reaches the model, only `supported` claims are kept and the rest counted, what the judge
reads is typed for the egress guard, and a model error fails the verification."""

import json
from typing import Any

import httpx2
import pytest
from agent_support import ScriptedModel, make_client, tool_context
from claims_support import Run, deadline, decision, passage, slot, text
from pydantic import SecretStr

from raindeer.agents.claims import ClaimRefusal, ModelClaim
from raindeer.agents.tools import READ_TOOLS, redacted
from raindeer.agents.verifier import (
    ClaimOutcome,
    Judgement,
    Verdict,
    VerdictReason,
    judge,
    load_slot_sources,
    verify_claims,
)
from raindeer.commands._framework import CommandServices
from raindeer.domain.claims import ObjectCitation, SectionCitation
from raindeer.domain.ids import new_id
from raindeer.domain.refs import ObjectRef, ObjectType
from raindeer.evals.seed import load_persona, seed_persona
from raindeer.llm.aliases import DEFAULT_EXTERNAL_ALIASES, Alias
from raindeer.llm.client import LlmClient
from raindeer.llm.errors import ModelUnavailableError
from raindeer.queries._view import open_view
from raindeer.queries.timeline import load_timeline
from raindeer.security.public import public_text

EMAIL = "testi.henkilo@example.com"
TOOLS = {tool.name: tool for tool in READ_TOOLS}


def answer(verdict: str, reason: str) -> dict[str, Any]:
    content = json.dumps({"verdict": verdict, "reason": reason})
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "created": 1_790_000_000,
        "model": "test-model",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
    }


def by_statement(messages: list[dict[str, Any]]) -> dict[str, Any]:
    """Judges by a word in the statement, so the answers don't depend on request order."""
    # The system text, the instruction, the statement, then one message per source.
    statement = messages[2]["content"]
    if "TUKEE" in statement:
        return answer("supported", "stated")
    if "OSIN" in statement:
        return answer("partly", "overstated")
    return answer("unsupported", "contradicted")


def judge_model(count: int) -> ScriptedModel:
    return ScriptedModel([by_statement] * count)


def statement(body: dict[str, Any]) -> str:
    content: str = body["messages"][2]["content"]
    return content


def sources(body: dict[str, Any]) -> list[str]:
    return [message["content"] for message in body["messages"][3:]]


async def verify(
    model: ScriptedModel, run: Run, claims: list[dict[str, Any]], **kwargs: Any
) -> Any:
    written = [ModelClaim.model_validate(c) for c in claims]
    async with make_client(model) as client:
        return await verify_claims(
            client, written, run.evidence, run.handles, run.sources, **kwargs
        )


async def test_only_supported_claims_are_kept_and_the_rest_counted() -> None:
    run = Run()
    handle = run.retrieve(passage())
    claims = [
        {"kind": "legal", "parts": [text("TUKEE ensimmäinen.")], "cites": [handle]},
        {"kind": "legal", "parts": [text("Ei pidä paikkaansa.")], "cites": [handle]},
        {"kind": "legal", "parts": [text("OSIN totta.")], "cites": [handle]},
        {"kind": "legal", "parts": [text("TUKEE toinen.")], "cites": [handle]},
    ]
    model = judge_model(4)

    result = await verify(model, run, claims)

    assert [c.parts[0].text for c in result.text.claims] == ["TUKEE ensimmäinen.", "TUKEE toinen."]  # type: ignore[union-attr]
    assert result.text.removed_claims == 2
    assert [c.claim for c in result.kept] == list(result.text.claims)
    assert [o.judgement.verdict for o in result.outcomes] == [  # type: ignore[union-attr]
        Verdict.SUPPORTED,
        Verdict.UNSUPPORTED,
        Verdict.PARTLY,
        Verdict.SUPPORTED,
    ]
    assert result.alias is Alias.VERIFY
    assert len(model.bodies) == 4
    assert {body["model"] for body in model.bodies} == {"raindeer-verify"}
    assert {body["response_format"]["json_schema"]["name"] for body in model.bodies} == {
        "Judgement"
    }


async def test_a_claim_citing_a_section_the_run_didnt_retrieve_never_reaches_the_model() -> None:
    run = Run()
    retrieved = run.retrieve(passage())
    not_retrieved = run.handles.handle(new_id())
    claims = [
        {"kind": "legal", "parts": [text("TUKEE.")], "cites": [not_retrieved]},
        {"kind": "legal", "parts": [text("TUKEE kolmekymmentä 30.")], "cites": [retrieved]},
        {"kind": "legal", "parts": [text("TUKEE.")], "cites": [retrieved]},
    ]
    model = judge_model(1)

    result = await verify(model, run, claims)

    assert len(model.bodies) == 1
    assert result.outcomes[:2] == (
        ClaimOutcome(refusal=ClaimRefusal.SECTION_NOT_RETRIEVED),
        ClaimOutcome(refusal=ClaimRefusal.DIGIT),
    )
    assert result.outcomes[2].kept
    assert (len(result.text.claims), result.text.removed_claims) == (1, 2)


async def test_no_claim_sends_no_request() -> None:
    run = Run()
    model = judge_model(0)
    result = await verify(model, run, [])
    assert (result.text.claims, result.text.removed_claims, model.bodies) == ((), 0, [])


async def test_the_judge_reads_the_passage_as_corpus_text_and_the_claim_redacted() -> None:
    run = Run()
    found = passage(subsections=("TEST Matti saa hakea muutosta.", "TEST toinen momentti."))
    handle = run.retrieve(found)
    claims = [{"kind": "legal", "parts": [text(f"TUKEE, kysy {EMAIL}.")], "cites": [handle]}]
    model = judge_model(1)

    await verify(model, run, claims)

    (body,) = model.bodies
    system, instruction, said, source = body["messages"]
    assert system["role"] == "system" and "verdict" in system["content"]
    assert [m["role"] for m in (instruction, said, source)] == ["user"] * 3
    assert instruction["content"] == "Check the statement against its sources.\n"
    assert EMAIL not in said["content"] and said["content"] == "TUKEE, kysy [EMAIL]."
    # Corpus text goes as it is: a name in a statute is no one's data (ADR-0022).
    assert source["content"] == (
        "Laki yleisestä asumistuesta (938/2014), 34 § Muutoksenhaku\n"
        "TEST Matti saa hakea muutosta.\nTEST toinen momentti."
    )
    # The section's id never goes; the judge needs its words, not its handle.
    sent = said["content"] + source["content"]
    assert str(found.section_version_id) not in sent and handle not in sent


async def test_the_judge_reads_slot_values_with_their_names() -> None:
    run = Run()
    source = decision()
    due = deadline(source)
    decision_handle, deadline_handle = run.returned(source), run.returned(due)
    run.subject = source.id
    claims = [
        {
            "kind": "case",
            "parts": [
                text("TUKEE tuki "),
                slot("decision.amount"),
                text(", tulot "),
                slot("decision.income_basis_monthly"),
                text(", aika "),
                slot("decision.period"),
                text(", valitus "),
                slot("decision.appeal.period_days"),
                text(", viimeistään "),
                slot("deadline.due_date", deadline_handle),
                text("."),
            ],
            "cites": [decision_handle],
        }
    ]
    model = judge_model(1)

    result = await verify(model, run, claims)

    assert statement(model.bodies[0]) == (
        "TUKEE tuki 412.00 EUR [decision.amount], tulot 980.00 EUR per month "
        "[decision.income_basis_monthly], aika 2026-09-01 to 2027-08-31 [decision.period], "
        "valitus 30 days [decision.appeal.period_days], viimeistään 2026-10-05 "
        "[deadline.due_date]."
    )
    assert result.text.claims[0].citations == (
        ObjectCitation(object=ObjectRef(type=ObjectType.DECISION, id=source.id)),
    )


async def test_the_judge_reads_the_output_that_returned_a_cited_object() -> None:
    run = Run()
    source = decision()
    output = await redacted(json.dumps({"id": "ref-1", "note": f"TEST {EMAIL}"}))
    handle = run.returned(source, output)
    claims = [{"kind": "case", "parts": [text("TUKEE.")], "cites": [handle]}]
    model = judge_model(1)

    await verify(model, run, claims)

    assert sources(model.bodies[0]) == [output]
    assert EMAIL not in str(model.bodies[0])


async def test_the_judge_reads_every_output_that_returned_a_cited_object() -> None:
    run = Run()
    source = decision()
    summary = await redacted(json.dumps({"id": "ref-1", "summary": "TEST"}))
    detail = await redacted(json.dumps({"id": "ref-1", "detail": "TEST"}))
    handle = run.returned(source, summary)
    run.returned(source, detail)
    model = judge_model(1)

    await verify(model, run, [{"kind": "case", "parts": [text("TUKEE.")], "cites": [handle]}])

    assert sources(model.bodies[0]) == [summary, detail]


async def test_the_judge_reads_a_catalog_entrys_text() -> None:
    run = Run()
    claims = [{"kind": "catalog", "parts": [text("TUKEE.")], "cites": ["referral.legal_aid"]}]
    model = judge_model(1)
    catalog = {"referral.legal_aid": public_text("TEST Oikeusaputoimisto neuvoo.")}

    result = await verify(model, run, claims, catalog=catalog)

    assert sources(model.bodies[0]) == ["TEST Oikeusaputoimisto neuvoo."]
    assert result.outcomes[0].kept


@pytest.mark.parametrize(
    ("verdict", "reason"),
    [("maybe", "stated"), ("supported", "value_mismatch"), ("unsupported", "stated")],
    ids=["unknown verdict", "supported without stated", "stated without supported"],
)
async def test_an_answer_invalid_twice_removes_its_claim(verdict: str, reason: str) -> None:
    run = Run()
    handle = run.retrieve(passage())
    invalid = answer(verdict, reason)
    model = ScriptedModel([invalid, invalid])

    result = await verify(
        model, run, [{"kind": "legal", "parts": [text("TUKEE.")], "cites": [handle]}]
    )

    assert result.outcomes == (ClaimOutcome(),)
    assert (result.text.claims, result.text.removed_claims) == ((), 1)


async def test_a_model_error_fails_the_verification() -> None:
    run = Run()
    handle = run.retrieve(passage())
    client = LlmClient(
        base_url="http://gateway.test",
        api_key=SecretStr("sk-test-key-not-a-secret"),
        transport=httpx2.MockTransport(lambda request: httpx2.Response(503)),
        max_retries=0,
        external_aliases=DEFAULT_EXTERNAL_ALIASES,
    )
    written = [
        ModelClaim.model_validate({"kind": "legal", "parts": [text("TUKEE.")], "cites": [handle]})
    ]

    async with client:
        with pytest.raises(ModelUnavailableError):
            await verify_claims(client, written, run.evidence, run.handles, run.sources)


async def test_judge_takes_one_checked_claim() -> None:
    # The eval's verifier precision (task 7.8b) judges labelled claims one by one.
    run = Run()
    found = passage()
    checked = run.check(
        {"kind": "legal", "parts": [text("TUKEE.")], "cites": [run.retrieve(found)]}
    )
    model = judge_model(1)
    async with make_client(model) as client:
        result = await judge(client, checked, run.evidence)  # type: ignore[arg-type]
    assert result == Judgement(verdict=Verdict.SUPPORTED, reason=VerdictReason.STATED)
    assert checked.claim.citations == (  # type: ignore[union-attr]
        SectionCitation(section_version_id=found.section_version_id),
    )


async def test_slot_sources_are_the_stored_objects_the_run_returned(
    services: CommandServices,
) -> None:
    user_id = await seed_persona(services, load_persona("aleksi"), f"TEST-{new_id()}")
    ctx = tool_context(services, user_id)
    async with open_view(services, user_id) as view:
        timeline = await load_timeline(view)
    (entry,) = [e for e in timeline.entries if e.kind == "deadline" and e.status == "proposed"]
    assert entry.source_decision_id is not None
    run = Run()
    found = await TOOLS["get_decision"].run(
        ctx, TOOLS["get_decision"].arguments(decision_id=entry.source_decision_id)
    )
    run.evidence.add(found)
    listed = await TOOLS["list_deadlines"].run(ctx, TOOLS["list_deadlines"].arguments())
    run.evidence.add(listed)
    # A decision no longer stored (or never the user's) gives no slot source.
    gone = ObjectRef(type=ObjectType.DECISION, id=new_id())
    run.evidence.add_object(gone, await redacted("{}"))

    sources = await load_slot_sources(services, user_id, run.evidence, entry.source_decision_id)

    assert set(sources.decisions) == {entry.source_decision_id}
    assert sources.decisions[entry.source_decision_id].amount is not None
    assert entry.id in sources.deadlines
    assert sources.subject == entry.source_decision_id
