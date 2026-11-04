"""The draft specs' golden cases (task 7.9, ADR-0025) against the personas and their golden
documents: each source decision is the persona's, fits the spec's source conditions and has the
values the spec's slots read, and the letter is written in the decision's language. The drafter's
recorded runs of these cases come with task 7.14."""

import pytest
from eval_agents_support import DECISION_SLOTS, GOLDEN, persona, resolve

from raindeer.domain.drafts import DraftFieldKind
from raindeer.domain.kinds import DocumentType, Locale
from raindeer.drafts.catalog import DraftSpec, GoldenCase, load_draft_specs
from raindeer.evals.agents.refs import GoldenObject, GoldenObjectType
from raindeer.evals.seed import PERSONAS

SPECS = load_draft_specs()


def cases() -> list[tuple[DraftSpec, GoldenCase]]:
    return [(spec, case) for spec in SPECS.values() for case in spec.golden_cases]


def case_id(case: tuple[DraftSpec, GoldenCase]) -> str:
    spec, golden = case
    return f"{spec.type}-{golden.persona}-{golden.document or 'none'}-{golden.language}"


@pytest.mark.parametrize("case", cases(), ids=case_id)
def test_a_golden_case_is_a_personas_object_that_fits_the_spec(
    case: tuple[DraftSpec, GoldenCase],
) -> None:
    spec, golden = case
    assert golden.persona in PERSONAS
    if golden.document is None:
        assert golden.language is Locale(persona(golden.persona).locale)
        return
    resolved = resolve(
        golden.persona,
        GoldenObject(
            type=GoldenObjectType.DECISION,
            document=golden.document,
            period_start=golden.period_start,
        ),
    )
    document = GOLDEN[golden.document]
    assert document.type is DocumentType.KELA_DECISION
    assert document.extraction is not None
    benefit, route = document.extraction["benefit"], document.extraction["appeal"]["type"]
    assert any(
        s.benefits and benefit in s.benefits and s.appeal_type in (None, route)
        for s in spec.sources
    ), f"{golden.document}: {benefit} by {route} isn't a source of {spec.type}"
    assert golden.language is Locale(document.language)
    for field in spec.fields:
        if field.kind is DraftFieldKind.SLOT:
            assert field.slot in DECISION_SLOTS
            assert resolved.has_slot(field.slot), f"{golden.document} lacks {field.slot}"


@pytest.mark.parametrize("spec", SPECS.values(), ids=lambda s: s.type)
def test_every_spec_has_a_golden_case_in_finnish(spec: DraftSpec) -> None:
    assert Locale.FI in {case.language for case in spec.golden_cases}
