"""The estimate judge on the cassettes `just record-estimates` wrote (task 11.5): the labelled AI
estimates of `evals/golden/what_if/estimates.yaml`, each judged three times by `verify_estimate`
on `raindeer-verify` (development mapping). The code checks give each case's labelled outcome,
and the recorded judgements replay as recorded."""

import json
from decimal import Decimal
from typing import Any

import pytest

from raindeer.agents.estimates import JUDGE_RUNS, EstimateReason
from raindeer.config import Settings
from raindeer.domain.estimates import Estimate
from raindeer.domain.values import Money
from raindeer.evals.what_if.estimate_cases import (
    CASSETTES_DIR,
    OUTCOMES_FILE,
    build_case,
    cases,
    cassette_path,
    outcome_data,
    read_outcomes,
    run_case,
)
from raindeer.llm.aliases import DEFAULT_EXTERNAL_ALIASES

CASES = {case.id: case for case in cases()}
# Recorded kept (2 of 3) against a dropping label: borderline cases whose majority varies between
# samples on v1 and v2 alike, accepted by the owner as sample variance (agent quality, Q.3 and
# Q.5, 2026-11-17). They still replay as recorded; R3 forbids a new sample of the same request.
ACCEPTED_AGAINST_LABEL = frozenset({"e-06", "e-11"})


@pytest.fixture
def settings() -> Settings:
    return Settings(
        database_url="postgresql://test",  # type: ignore[arg-type]
        llm_base_url="http://gateway.test",
        llm_api_key="sk-test-key-not-a-secret",  # type: ignore[arg-type]
        llm_external_aliases=DEFAULT_EXTERNAL_ALIASES,
    )


def _interactions(case_id: str) -> list[dict[str, Any]]:
    data = json.loads(cassette_path(CASES[case_id]).read_text(encoding="utf-8"))
    interactions: list[dict[str, Any]] = data["interactions"]
    return interactions


def test_every_case_has_its_cassette_and_outcome_and_no_others() -> None:
    assert {cassette_path(case) for case in CASES.values()} == set(CASSETTES_DIR.glob("e-*.json"))
    assert set(CASSETTES_DIR.glob("*.json")) - set(CASSETTES_DIR.glob("e-*.json")) == {
        OUTCOMES_FILE
    }
    assert set(read_outcomes()) == set(CASES)


def test_the_set_has_each_kind_of_label() -> None:
    labels = [case.label for case in CASES.values()]
    assert len(labels) >= 10
    assert set(labels) >= {
        EstimateReason.STATED,
        EstimateReason.INPUT_MISUSED,
        EstimateReason.WRONG_RULE,
        EstimateReason.ENGINE_COVERS,
    }


@pytest.mark.parametrize("case_id", sorted(CASES))
async def test_each_case_passes_or_fails_the_code_checks_as_labelled(case_id: str) -> None:
    case = CASES[case_id]
    built = await build_case(case)
    if case.code is None:
        assert isinstance(built.checked, Estimate)
        assert built.checked == built.judged
    else:
        assert built.checked is case.code
    # The judge reads the labelled estimate: its working recomputes to its amount.
    assert built.judged.amount == Money(cents=int(Decimal(case.estimate.amount) * 100))


@pytest.mark.parametrize("case_id", sorted(CASES))
async def test_each_case_replays_its_recorded_judgements(settings: Settings, case_id: str) -> None:
    case = CASES[case_id]
    found = await run_case(settings, "replay", case)
    assert outcome_data(found) == read_outcomes()[case_id]
    expected = case.label is EstimateReason.STATED
    assert found.kept is (not expected if case_id in ACCEPTED_AGAINST_LABEL else expected)


@pytest.mark.parametrize("case_id", sorted(CASES))
def test_each_run_was_recorded_with_its_number_and_reached_the_judge_unredacted(
    case_id: str,
) -> None:
    instructions = set()
    for interaction in _interactions(case_id):
        messages = interaction["body"]["messages"]
        instructions.add(messages[1]["content"])
        assert messages[2]["content"] == CASES[case_id].question
        shown = messages[3]["content"]
        assert "[NAME]" not in shown
        for item in CASES[case_id].estimate.inputs:
            assert f'"{item.value}"' in shown
    assert instructions == {
        f"Check the estimate against its sources. This is check {run} of three.\n"
        for run in range(1, JUDGE_RUNS + 1)
    }
