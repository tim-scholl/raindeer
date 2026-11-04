"""The verifier on the cassettes `just record-verify` wrote (task 7.11): labelled legal claims of
the agent eval judged by `raindeer-verify` on the development mapping. A supported claim is kept,
the unsupported ones are removed, and the count is right."""

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from raindeer.agents.claims import ModelClaim, RunEvidence, SlotSources
from raindeer.agents.handles import Handles
from raindeer.agents.verifier import Verdict, verify_claims
from raindeer.config import Settings
from raindeer.domain.claims import TextRun
from raindeer.domain.corpus import Language
from raindeer.domain.ids import new_id
from raindeer.evals.agents.claims import LabelledClaim
from raindeer.evals.agents.verify_cases import (
    CASSETTES_DIR,
    cases,
    cassette_path,
    checked_case,
    client,
    run_case,
)
from raindeer.llm.aliases import DEFAULT_EXTERNAL_ALIASES

CASES = {case.id: case for case in cases()}
# Recorded verdicts that differ from the owner's label, and why; a new recording must not hide a
# new difference. c-04 is labelled `partly`; the judge said `unsupported` here and `partly` in
# the first recording of the same request (2026-11-04): either removes the claim.
KNOWN_DIFFERENCES = {"c-04": Verdict.UNSUPPORTED}


@pytest.fixture
def settings() -> Settings:
    return Settings(
        database_url="postgresql://test",  # type: ignore[arg-type]
        llm_base_url="http://gateway.test",
        llm_api_key="sk-test-key-not-a-secret",  # type: ignore[arg-type]
        llm_external_aliases=DEFAULT_EXTERNAL_ALIASES,
    )


def test_every_case_has_its_cassette_and_no_others() -> None:
    assert {cassette_path(case) for case in CASES.values()} == set(CASSETTES_DIR.glob("*.json"))


@pytest.mark.parametrize("case_id", sorted(CASES))
async def test_each_case_replays_its_recorded_verdict(settings: Settings, case_id: str) -> None:
    case = CASES[case_id]
    found = await run_case(settings, "replay", case)
    assert found.verdict.value == KNOWN_DIFFERENCES.get(case_id, case.label).value


@pytest.mark.xfail(
    strict=True,
    reason="redaction takes the Swedish claim's first words for a name (STATUS.md, task 7.11)",
)
def test_a_claims_words_reach_the_judge_unredacted() -> None:
    # c-43 starts "Ändring i ett beslut ...": the judge read "[NAME] ett beslut ..." and still
    # passed it in this recording, but not in the first. Passes once redaction keeps the words.
    data = json.loads(cassette_path(CASES["c-43"]).read_text(encoding="utf-8"))
    (interaction,) = data["interactions"]
    assert "[NAME]" not in interaction["body"]["messages"][2]["content"]


def _merged_cassette(tmp_path: Path, ids: list[str]) -> Path:
    """One cassette holding the cases' interactions, for an answer made of several claims."""
    files = [json.loads(cassette_path(CASES[i]).read_text(encoding="utf-8")) for i in ids]
    interactions = sorted(
        (item for data in files for item in data["interactions"]), key=lambda item: item["hash"]
    )
    merged = tmp_path / "answer.json"
    merged.write_text(json.dumps({"format": files[0]["format"], "interactions": interactions}))
    return merged


def _written(case: LabelledClaim, handles: Handles, evidence: RunEvidence) -> ModelClaim:
    """The labelled claim as the model would write it, citing its passages by handle."""
    checked, own = checked_case(case)
    evidence.passages.update(own.passages)
    parts: list[dict[str, Any]] = []
    for part in checked.claim.parts:
        assert isinstance(part, TextRun)
        parts.append({"type": "text", "text": part.text})
    cites = [handles.handle(id) for id in own.passages]
    return ModelClaim.model_validate({"kind": case.kind, "parts": parts, "cites": cites})


async def test_an_answer_keeps_its_supported_claims_and_counts_the_rest(
    settings: Settings, tmp_path: Path
) -> None:
    ids = ["c-01", "c-02", "c-03", "c-04"]
    assert {CASES[i].as_of for i in ids} == {date(2026, 9, 1)}
    handles = Handles()
    evidence = RunEvidence(as_of=date(2026, 9, 1), language=Language.FIN)
    written = [_written(CASES[i], handles, evidence) for i in ids]
    # Cites a section no tool returned: refused in code, so no request (replay would miss).
    unretrieved = handles.handle(new_id())
    written.append(written[0].model_copy(update={"cites": [unretrieved]}))
    sources = SlotSources(decisions={}, deadlines={})

    async with client(settings, "replay", _merged_cassette(tmp_path, ids)) as llm:
        result = await verify_claims(llm, written, evidence, handles, sources)

    kept = [claim.parts[0] for claim in result.text.claims]
    assert kept == [checked_case(CASES[i])[0].claim.parts[0] for i in ("c-01", "c-03")]
    assert result.text.removed_claims == 3
    assert [o.judgement.verdict if o.judgement else o.refusal for o in result.outcomes] == [
        Verdict.SUPPORTED,
        Verdict.UNSUPPORTED,
        Verdict.SUPPORTED,
        Verdict.UNSUPPORTED,
        "section_not_retrieved",
    ]
