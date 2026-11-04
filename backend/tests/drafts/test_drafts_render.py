"""A draft's body from its spec's template, fields and slots, and the fields a draft accepts
(task 7.10, ADR-0025).

The renderer runs on the repository's four specs; the field checks on the appeal spec, and the
total cap on a spec built here, since the loader keeps the files' limits under it.
"""

from datetime import UTC, date, datetime
from typing import Any

import pytest

from raindeer.domain.drafts import DRAFT_SLOTS, DRAFT_TEXT_LIMIT, DraftType
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import AppealType, Authority, BenefitCode, Locale
from raindeer.domain.models import AppealInstructions, Decision
from raindeer.domain.statuses import DecisionStatus
from raindeer.drafts.catalog import PLACEHOLDER, DraftSpec, load_draft_specs
from raindeer.drafts.fields import field_problems
from raindeer.drafts.render import draft_slots, render_body

SPECS = load_draft_specs()
APPEAL = SPECS[DraftType.APPEAL]
DATA_REQUEST = SPECS[DraftType.DATA_REQUEST]
CHANGE_REPORT = SPECS[DraftType.CHANGE_REPORT]
SLOTS = {"decision.decision_date": date(2026, 9, 28)}
HOUSING = BenefitCode.HOUSING_ALLOWANCE


def _decision(**fields: Any) -> Decision:
    now = datetime(2026, 10, 1, tzinfo=UTC)
    values: dict[str, Any] = {
        "id": new_id(),
        "user_id": new_id(),
        "origin_event_id": new_id(),
        "created_at": now,
        "updated_at": now,
        "document_id": new_id(),
        "authority": Authority.KELA,
        "benefit": HOUSING,
        "decision_date": date(2026, 9, 28),
        "appeal": AppealInstructions(
            type=AppealType.APPEAL, recipient="TEST board", period_days=30
        ),
        "status": DecisionStatus.ACTIVE,
        **fields,
    }
    return Decision(**values)


# --- Slots -----------------------------------------------------------------------------------


def test_every_draft_slot_resolves_from_a_decision() -> None:
    assert set(draft_slots(_decision())) == DRAFT_SLOTS


def test_the_slots_are_the_decisions_own_values() -> None:
    assert draft_slots(_decision(decision_date=date(2026, 5, 4))) == {
        "decision.decision_date": date(2026, 5, 4)
    }


# --- The body --------------------------------------------------------------------------------


@pytest.mark.parametrize("spec", list(SPECS.values()), ids=lambda s: s.type)
@pytest.mark.parametrize("language", [Locale.FI, Locale.SV])
def test_every_placeholder_is_filled_in(spec: DraftSpec, language: Locale) -> None:
    benefit = min(spec.benefits()) if spec.benefits() else None
    slots = SLOTS if any(f.slot for f in spec.fields) else {}

    body = render_body(spec, language, {}, slots, benefit)

    assert PLACEHOLDER.search(body) is None
    assert "{" not in body and "}" not in body


def test_an_appeal_names_the_board_the_decision_date_and_the_benefit() -> None:
    fields = {"demand": "TEST demand", "grounds": "TEST grounds"}

    body = render_body(APPEAL, Locale.FI, fields, SLOTS, HOUSING)

    assert "Vastaanottaja: Sosiaaliturva-asioiden muutoksenhakulautakunta\n" in body
    # The letter's date as Finnish letters write it.
    assert "Päätöksen päivämäärä: 28.9.2026\n" in body
    assert "Etuus: yleinen asumistuki\n" in body
    assert "Vaatimukset\nTEST demand\n" in body
    assert "Perustelut\nTEST grounds\n" in body


def test_a_swedish_letter_takes_the_swedish_names() -> None:
    body = render_body(APPEAL, Locale.SV, {}, SLOTS, BenefitCode.YLEISTUKI)

    assert body.startswith("BESVÄR\n")
    assert "Mottagare: Besvärsnämnden för social trygghet\n" in body
    assert "Beslutets datum: 28.9.2026\n" in body
    assert "Förmån: allmänt stöd\n" in body


def test_an_empty_optional_field_drops_its_line() -> None:
    fields = {"demand": "TEST demand", "grounds": "TEST grounds", "own_words": ""}

    body = render_body(APPEAL, Locale.FI, fields, SLOTS, HOUSING)

    # The line and one of the blank lines around it go, so no gap is left.
    assert "Perustelut\nTEST grounds\n\nLiitteet\n" in body
    assert "\n\n\n" not in body
    # The last attachment line too: only the copy of the decision is listed.
    assert "- Jäljennös päätöksestä, johon haen muutosta\n\nPäiväys" in body


def test_a_filled_optional_field_keeps_its_line() -> None:
    fields = {"grounds": "TEST grounds", "own_words": "TEST own", "attachments": "- TEST payslip"}

    body = render_body(APPEAL, Locale.FI, fields, SLOTS, HOUSING)

    assert "Perustelut\nTEST grounds\n\nTEST own\n\nLiitteet\n" in body
    assert "johon haen muutosta\n- TEST payslip\n" in body


def test_an_empty_required_field_leaves_its_place_empty() -> None:
    body = render_body(APPEAL, Locale.FI, {}, SLOTS, HOUSING)

    assert "Vaatimukset\n\n\nPerustelut\n\n\n" in body


def test_text_with_braces_or_line_breaks_is_kept_as_written() -> None:
    fields = {"grounds": "TEST {demand}\nTEST second line"}

    body = render_body(APPEAL, Locale.FI, fields, SLOTS, HOUSING)

    assert "Perustelut\nTEST {demand}\nTEST second line\n" in body


def test_choices_are_written_as_their_words_in_the_letter() -> None:
    fields = {"recipient": "tax_administration", "reply_format": "electronic"}

    finnish = render_body(DATA_REQUEST, Locale.FI, fields, {}, None)
    swedish = render_body(DATA_REQUEST, Locale.SV, fields, {}, None)

    assert "Vastaanottaja: Verohallinto\n" in finnish
    assert "Pyydän toimittamaan tiedot sähköisesti." in finnish
    assert "Mottagare: Skatteförvaltningen\n" in swedish
    assert "i elektronisk form" in swedish


def test_a_choice_not_made_yet_is_empty() -> None:
    body = render_body(DATA_REQUEST, Locale.FI, {"recipient": ""}, {}, None)

    assert "Vastaanottaja: \n" in body


def test_a_change_report_writes_its_change_kind() -> None:
    fields = {"change_kind": "income", "change_date": "TEST 1.10.", "change_description": "TEST"}

    body = render_body(CHANGE_REPORT, Locale.FI, fields, SLOTS, BenefitCode.TOIMEENTULOTUKI)

    assert "Muutos\nTulot ovat muuttuneet.\nMuutoksen ajankohta: TEST 1.10.\n" in body
    assert "Etuus: perustoimeentulotuki\n" in body


def test_an_unresolved_slot_is_refused() -> None:
    with pytest.raises(ValueError, match="slot"):
        render_body(APPEAL, Locale.FI, {}, {}, HOUSING)


def test_a_letter_about_a_benefit_needs_the_benefit() -> None:
    with pytest.raises(ValueError, match="benefit"):
        render_body(APPEAL, Locale.FI, {}, SLOTS, None)


def test_a_language_without_a_template_is_refused() -> None:
    with pytest.raises(ValueError, match="language"):
        render_body(APPEAL, Locale.EN, {}, SLOTS, HOUSING)


# --- The fields a draft accepts ----------------------------------------------------------------


def _problems(
    changed: dict[str, str], stored: dict[str, Any] | None = None, *, by_agent: bool = False
) -> list[dict[str, Any]]:
    return field_problems(APPEAL, stored or {}, changed, by_agent=by_agent)


def test_spec_fields_within_their_limits_are_accepted() -> None:
    changed = {"demand": "x" * 1500, "grounds": "x" * 6000, "own_words": "", "attachments": "x"}

    assert _problems(changed) == []


def test_an_unknown_field_is_refused_without_its_name() -> None:
    assert _problems({"reason": "x", "demand": "x"}) == [
        {"loc": ["fields"], "type": "unknown_field"}
    ]


def test_a_slot_is_the_systems_to_fill() -> None:
    assert _problems({"decision_date": "x"}) == [
        {"loc": ["fields", "decision_date"], "type": "slot_field"}
    ]


def test_a_text_over_its_limit_is_refused() -> None:
    assert _problems({"demand": "x" * 1501, "attachments": "x" * 1001}) == [
        {"loc": ["fields", "demand"], "type": "too_long"},
        {"loc": ["fields", "attachments"], "type": "too_long"},
    ]


def test_a_choice_takes_only_its_codes() -> None:
    def problems(value: str) -> list[dict[str, Any]]:
        return field_problems(DATA_REQUEST, {}, {"reply_format": value}, by_agent=False)

    assert problems("paper") == []
    # Empty: not chosen (again).
    assert problems("") == []
    assert problems("fax") == [{"loc": ["fields", "reply_format"], "type": "unknown_code"}]


def test_the_recipient_choice_takes_the_recipients_codes() -> None:
    def problems(value: str) -> list[dict[str, Any]]:
        return field_problems(DATA_REQUEST, {}, {"recipient": value}, by_agent=False)

    assert problems("kela") == []
    assert problems("electronic") == [{"loc": ["fields", "recipient"], "type": "unknown_code"}]


@pytest.mark.parametrize("name", ["demand", "own_words"])
def test_an_agent_writes_no_text(name: str) -> None:
    assert _problems({name: "x"}, by_agent=True) == [
        {"loc": ["fields", name], "type": "agent_choice_only"}
    ]


def test_an_agent_may_make_a_choice() -> None:
    changed = {"recipient": "kela", "reply_format": "paper"}

    assert field_problems(DATA_REQUEST, {}, changed, by_agent=True) == []


def _wide_spec() -> DraftSpec:
    """The appeal spec with field limits the loader would refuse: their sum is over the cap."""
    fields = tuple(
        f.model_copy(update={"max_length": 10_000}) if f.max_length else f for f in APPEAL.fields
    )
    return APPEAL.model_copy(update={"fields": fields})


def test_the_total_over_all_fields_is_capped() -> None:
    spec = _wide_spec()
    stored = {"grounds": "x" * 10_000, "own_words": "x" * 5_000}

    at_cap = field_problems(spec, stored, {"demand": "x" * 5_000}, by_agent=False)
    over = field_problems(spec, stored, {"demand": "x" * 5_001}, by_agent=False)

    assert at_cap == []
    assert over == [{"loc": ["fields"], "type": "total_too_long"}]
    assert DRAFT_TEXT_LIMIT == 10_000 + 5_000 + 5_000


def test_the_total_counts_the_merged_fields() -> None:
    spec = _wide_spec()
    # Replacing a long text with a short one brings the draft under the cap again.
    stored = {"grounds": "x" * 10_000, "own_words": "x" * 10_000, "demand": "x"}

    assert field_problems(spec, stored, {"grounds": ""}, by_agent=False) == []
