"""What a recorded agent eval run keeps for its replay to reproduce (task 7.16): each run's
outcome with a fingerprint of the claims it showed, each labelled claim's verdict and the tokens
per alias, and the tally of tokens the gateway's answers report."""

import json
from datetime import date
from pathlib import Path
from uuid import uuid4

import httpx2
from pydantic import SecretStr

from raindeer.agents.claims import RunEvidence, SlotSources
from raindeer.agents.tools import ToolOutput
from raindeer.agents.verifier import Verdict
from raindeer.corpus.tools import Passage
from raindeer.domain.claims import Claim, ClaimKind, SectionCitation, ShownClaim, TextRun
from raindeer.domain.corpus import Language
from raindeer.domain.kinds import Locale
from raindeer.evals.agents.outcomes import differing, outcomes_of, read_outcomes, write_outcomes
from raindeer.evals.agents.runs import AgentRun, EvalRuns, RunKind, ShownRun
from raindeer.evals.agents.usage import CountingTransport, UsageTally
from raindeer.llm.aliases import DEFAULT_EXTERNAL_ALIASES, Alias
from raindeer.llm.client import LlmClient
from raindeer.llm.tracing import ModelTracer
from raindeer.llm.types import CallContext, Message
from raindeer.security.pii import redact

SEPTEMBER = date(2026, 9, 1)


def _passage(section_version_id: object) -> Passage:
    return Passage(
        section_version_id=section_version_id,
        statute_id="938/2014",
        section_key="35",
        label="35 §",
        heading="TEST Muutoksenhaku",
        subsections=("TEST Päätökseen saa hakea muutosta.",),
        valid_from=date(2015, 1, 1),
        valid_to=None,
        repealed=False,
    )


def _answer(words: str, section_version_id: object | None = None) -> ShownRun:
    """An answer with one legal claim citing § 35, under a section version id of its own: each
    run ingests the corpus afresh, so the ids differ between a recording and its replay."""
    version = section_version_id or uuid4()
    evidence = RunEvidence(as_of=SEPTEMBER, language=Language.FIN)
    evidence.add(ToolOutput(text=redact("{}"), passages=(_passage(version),)))
    claim = Claim(
        kind=ClaimKind.LEGAL,
        parts=(TextRun(text=words),),
        citations=(SectionCitation(section_version_id=version),),
    )
    run = AgentRun(evidence=evidence, claims=(ShownClaim(claim=claim),))
    return ShownRun(
        "in-01", RunKind.ANSWER, Locale.FI, run, SlotSources(decisions={}, deadlines={}), {}
    )


def _runs(shown: ShownRun, verdict: Verdict | None = Verdict.SUPPORTED) -> EvalRuns:
    return EvalRuns(shown=(shown,), verdicts={"c-01": verdict})


def test_a_replay_with_new_ids_reproduces_the_recording() -> None:
    usage = UsageTally()
    recorded = outcomes_of(_runs(_answer("TEST Valitus toimitetaan Kelalle.")), usage)
    replayed = outcomes_of(_runs(_answer("TEST Valitus toimitetaan Kelalle.")), usage)

    assert recorded == replayed
    assert differing(recorded, replayed) == []
    (run,) = recorded["runs"].values()
    assert run["claims"] == 1 and run["failure"] is None


def test_a_changed_claim_verdict_or_tally_is_named() -> None:
    usage = UsageTally()
    recorded = outcomes_of(_runs(_answer("TEST Valitus toimitetaan Kelalle.")), usage)
    other_words = outcomes_of(_runs(_answer("TEST Valitus toimitetaan lautakunnalle.")), usage)
    other_verdict = outcomes_of(_runs(_answer("TEST Valitus toimitetaan Kelalle."), None), usage)
    more = UsageTally()
    more.add("raindeer-verify", {"prompt_tokens": 3, "completion_tokens": 1})
    other_usage = outcomes_of(_runs(_answer("TEST Valitus toimitetaan Kelalle.")), more)

    assert differing(recorded, other_words) == ["runs/in-01"]
    assert differing(recorded, other_verdict) == ["verdicts/c-01"]
    assert differing(recorded, other_usage) == ["usage/raindeer-verify"]


def test_the_outcomes_hold_no_claim_text(tmp_path: Path) -> None:
    outcomes = outcomes_of(_runs(_answer("TEST tunnisteteksti, jota ei tallenneta.")), UsageTally())
    path = tmp_path / "outcomes.json"

    write_outcomes(path, outcomes)

    assert "tunnisteteksti" not in path.read_text(encoding="utf-8")
    assert read_outcomes(path) == json.loads(json.dumps(outcomes))
    assert read_outcomes(tmp_path / "missing.json") is None


def test_a_cited_section_changes_the_fingerprint() -> None:
    usage = UsageTally()
    shown = _answer("TEST Valitus toimitetaan Kelalle.")
    moved = _passage(uuid4()).model_copy(update={"section_key": "34", "label": "34 §"})
    other = _answer("TEST Valitus toimitetaan Kelalle.", moved.section_version_id)
    other.run.evidence.passages[moved.section_version_id] = moved

    assert differing(outcomes_of(_runs(shown), usage), outcomes_of(_runs(other), usage)) == [
        "runs/in-01"
    ]


async def test_the_tally_counts_each_call_and_its_tokens_by_alias() -> None:
    def answer(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        if body["model"] == "raindeer-embed":
            return httpx2.Response(
                200,
                json={
                    "object": "list",
                    "data": [{"object": "embedding", "index": 0, "embedding": [0.1]}],
                    "model": "test-model",
                    "usage": {"prompt_tokens": 5, "total_tokens": 5},
                },
            )
        return httpx2.Response(429, json={"error": {"message": "TEST"}})

    tally = UsageTally()
    transport = CountingTransport(httpx2.MockTransport(answer), tally)
    async with httpx2.AsyncClient(transport=transport, base_url="http://gateway.test") as http:
        await http.post("/v1/embeddings", json={"model": "raindeer-embed", "input": ["a"]})
        await http.post("/v1/embeddings", json={"model": "raindeer-embed", "input": ["b"]})
        await http.post("/v1/chat/completions", json={"model": "raindeer-small", "messages": []})

    assert tally.as_json() == {
        "raindeer-embed": {"calls": 2, "prompt_tokens": 10, "completion_tokens": 0},
        # A refused call costs nothing but is counted.
        "raindeer-small": {"calls": 1, "prompt_tokens": 0, "completion_tokens": 0},
    }


async def test_the_tally_sees_the_client_s_calls() -> None:
    def answer(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200,
            json={
                "id": "chatcmpl-test",
                "object": "chat.completion",
                "created": 1_790_000_000,
                "model": "test-model",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "TEST"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
            },
        )

    tally = UsageTally()
    client = LlmClient(
        base_url="http://gateway.test",
        api_key=SecretStr("sk-test-key-not-a-secret"),
        transport=CountingTransport(httpx2.MockTransport(answer), tally),
        max_retries=0,
        tracer=ModelTracer.disabled(),
        external_aliases=DEFAULT_EXTERNAL_ALIASES,
    )
    async with client:
        await client.chat(
            Alias.SMALL,
            [Message("user", redact("TEST"))],
            CallContext(prompt_name="test", prompt_version="v1"),
        )

    assert tally.as_json() == {
        "raindeer-small": {"calls": 1, "prompt_tokens": 11, "completion_tokens": 7}
    }
