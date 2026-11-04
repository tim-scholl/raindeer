"""Draft type specs, `docs/catalog/drafts` (ADR-0025, task 7.9).

The repository's four specs load with the conditions ADR-0025 sets for them. The loader's
refusals are pinned on a small spec, one change each. The citations against the corpus are
checked on the fixtures in `tests/corpus/test_corpus_draft_citations.py`, the golden cases
against the personas in `tests/evals/test_eval_draft_specs.py`.
"""

import copy
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from raindeer.corpus.statutes import STATUTES
from raindeer.domain.corpus import BenefitTag
from raindeer.domain.drafts import DRAFT_SLOTS, DRAFT_TEXT_LIMIT, DraftFieldKind, DraftType
from raindeer.domain.kinds import AppealType, BenefitCode, Locale
from raindeer.domain.refs import ObjectType
from raindeer.drafts.catalog import (
    DRAFT_SPECS_DIR,
    DraftSpec,
    DraftSpecError,
    load_draft_specs,
)
from raindeer.evals.agents.refs import SLOT_NAMES

SPECIFIED = {
    DraftType.APPEAL,
    DraftType.RECONSIDERATION_REQUEST,
    DraftType.CHANGE_REPORT,
    DraftType.DATA_REQUEST,
}
SPECS = load_draft_specs()

# --- The repository's specs ----------------------------------------------------------------------


def test_the_specs_load_from_docs() -> None:
    assert DRAFT_SPECS_DIR.parts[-3:] == ("docs", "catalog", "drafts")
    assert set(SPECS) == SPECIFIED


@pytest.mark.parametrize("draft_type", sorted(SPECIFIED))
def test_every_letter_is_in_finnish_and_swedish(draft_type: DraftType) -> None:
    spec = SPECS[draft_type]
    assert set(spec.languages) == {Locale.FI, Locale.SV}
    assert set(spec.templates) == {Locale.FI, Locale.SV}


def test_an_appeal_starts_from_a_decision_appealed_by_valitus() -> None:
    (source,) = SPECS[DraftType.APPEAL].sources
    assert source.object_type is ObjectType.DECISION
    assert source.appeal_type is AppealType.APPEAL
    assert set(source.benefits) == {BenefitCode.HOUSING_ALLOWANCE, BenefitCode.YLEISTUKI}


def test_a_reconsideration_request_starts_from_a_decision_with_that_route() -> None:
    (source,) = SPECS[DraftType.RECONSIDERATION_REQUEST].sources
    assert source.appeal_type is AppealType.RECONSIDERATION
    assert source.benefits == (BenefitCode.TOIMEENTULOTUKI,)


def test_a_data_request_starts_from_nothing_and_quotes_the_gdpr() -> None:
    spec = SPECS[DraftType.DATA_REQUEST]
    assert spec.sources == ()
    assert spec.required_citations == ()
    assert [text.source_id for text in spec.legal_texts] == ["2016/679"]
    assert len(spec.recipients) > 1
    assert not [f for f in spec.fields if f.kind is DraftFieldKind.DRAFTED]


@pytest.mark.parametrize("draft_type", sorted(SPECIFIED - {DraftType.DATA_REQUEST}))
def test_every_accepted_benefit_cites_its_own_act(draft_type: DraftType) -> None:
    spec = SPECS[draft_type]
    for benefit in spec.benefits():
        tag = BenefitTag(benefit.value)
        tags = {t for c in spec.citations_for(benefit) for t in STATUTES[c.statute].benefit_tags}
        assert tag in tags, benefit
        # Another benefit's act is never cited for it.
        others = tags - {tag, BenefitTag.PROCEDURE}
        assert not others, benefit


def test_draft_slots_are_slots_the_resolver_must_cover() -> None:
    assert DRAFT_SLOTS <= SLOT_NAMES


# --- The loader ----------------------------------------------------------------------------------

VALID: dict[str, Any] = {
    "type": "appeal",
    "version": 1,
    "description": "TEST appeal",
    "languages": ["fi", "sv"],
    "sources": [
        {"object_type": "decision", "appeal_type": "appeal", "benefits": ["housing_allowance"]}
    ],
    "benefit_names": {"housing_allowance": {"fi": "TEST asumistuki", "sv": "TEST bostadsbidrag"}},
    "recipients": [
        {"code": "test_board", "name": {"fi": "TEST lautakunta", "sv": "TEST nämnd", "en": "TEST"}}
    ],
    "where_to_submit": [
        {"code": "test_post", "text": {"fi": "TEST posti", "sv": "TEST post", "en": "TEST post"}}
    ],
    "fields": [
        {"name": "decision_date", "kind": "slot", "slot": "decision.decision_date"},
        {"name": "grounds", "kind": "drafted", "max_length": 4000},
        {"name": "own_words", "kind": "user_text", "required": False, "max_length": 4000},
        {
            "name": "tone",
            "kind": "choice",
            "codes": {"plain": {"fi": "TEST tavallinen", "sv": "TEST vanlig"}},
        },
    ],
    "templates": {
        "fi": "TEST {recipient}\n{benefit_name} {decision_date}\n{grounds}\n{own_words}\n{tone}\n",
        "sv": "TEST {recipient}\n{benefit_name} {decision_date}\n{grounds}\n{own_words}\n{tone}\n",
    },
    "required_citations": [
        {
            "statute": "938/2014",
            "section": "34",
            "benefit": "housing_allowance",
            "quote": {"fi": "TEST valitus", "sv": "TEST besvär"},
        }
    ],
    "golden_cases": [
        {
            "persona": "aleksi",
            "document": "aleksi-housing-allowance-revised",
            "period_start": "2026-09-01",
            "language": "fi",
            "choices": {"tone": "plain"},
        }
    ],
}

type Change = Callable[[dict[str, Any]], None]


def write(directory: Path, spec: dict[str, Any], name: str = "appeal.yaml") -> Path:
    path = directory / name
    path.write_text(yaml.safe_dump(spec, allow_unicode=True), encoding="utf-8")
    return path


def changed(change: Change) -> dict[str, Any]:
    spec = copy.deepcopy(VALID)
    change(spec)
    return spec


def field(spec: dict[str, Any], name: str) -> dict[str, Any]:
    (found,) = [f for f in spec["fields"] if f["name"] == name]
    return found


def both_templates(old: str, new: str) -> Change:
    def change(spec: dict[str, Any]) -> None:
        for locale in ("fi", "sv"):
            spec["templates"][locale] = spec["templates"][locale].replace(old, new)

    return change


def test_the_small_spec_loads(tmp_path: Path) -> None:
    write(tmp_path, VALID)
    spec = load_draft_specs(tmp_path)[DraftType.APPEAL]
    assert isinstance(spec, DraftSpec)
    assert [f.name for f in spec.fields] == ["decision_date", "grounds", "own_words", "tone"]
    # A field is required unless the spec says otherwise.
    assert field(VALID, "grounds").get("required") is None
    assert spec.field("grounds").required


def set_key(path: str, value: object) -> Change:
    def change(spec: dict[str, Any]) -> None:
        *parents, last = path.split(".")
        target: Any = spec
        for part in parents:
            target = target[int(part)] if part.isdigit() else target[part]
        target[last] = value

    return change


def drop_key(path: str) -> Change:
    def change(spec: dict[str, Any]) -> None:
        *parents, last = path.split(".")
        target: Any = spec
        for part in parents:
            target = target[int(part)] if part.isdigit() else target[part]
        del target[last]

    return change


def add_field(entry: dict[str, Any], placeholder: bool = True) -> Change:
    def change(spec: dict[str, Any]) -> None:
        spec["fields"].append(entry)
        if placeholder:
            for locale in ("fi", "sv"):
                spec["templates"][locale] += "{" + entry["name"] + "}\n"

    return change


REFUSALS: list[tuple[str, Change]] = [
    ("unknown key", set_key("tone_of_voice", "formal")),
    ("unknown draft type", set_key("type", "complaint")),
    ("a letter in English", set_key("languages", ["fi", "en"])),
    ("a template missing for a language", drop_key("templates.sv")),
    ("a template for a language the spec doesn't name", set_key("languages", ["fi"])),
    # Field kinds and their limits.
    ("user text without a limit", drop_key("fields.2.max_length")),
    ("drafted text without a limit", drop_key("fields.1.max_length")),
    ("a limit on a choice", set_key("fields.3.max_length", 10)),
    ("a choice without codes", drop_key("fields.3.codes")),
    ("codes on user text", set_key("fields.2.codes", {"x": {"fi": "TEST", "sv": "TEST"}})),
    ("a slot without its name", drop_key("fields.0.slot")),
    ("a slot no draft may use", set_key("fields.0.slot", "decision.amount")),
    ("a slot name on drafted text", set_key("fields.1.slot", "decision.decision_date")),
    ("a choice label missing a language", set_key("fields.3.codes.plain", {"fi": "TEST"})),
    ("a repeated field name", add_field({"name": "grounds", "kind": "drafted", "max_length": 9})),
    (
        "a field named like a catalog placeholder",
        add_field({"name": "benefit_name", "kind": "user_text", "max_length": 9}),
    ),
    (
        "limits above the draft's total",
        set_key("fields.2.max_length", DRAFT_TEXT_LIMIT),
    ),
    # Source conditions.
    (
        "an appeal from a reconsideration decision",
        set_key("sources.0.appeal_type", "reconsideration"),
    ),
    ("an appeal without a source", set_key("sources", [])),
    ("an appeal route on a fact", set_key("sources.0.object_type", "fact")),
    ("benefits without their names", set_key("benefit_names", {})),
    (
        "names of a benefit no source takes",
        set_key("benefit_names.yleistuki", {"fi": "T", "sv": "T"}),
    ),
    ("a benefit name missing a language", set_key("benefit_names.housing_allowance", {"fi": "T"})),
    # Recipients and where to submit.
    ("no recipient", set_key("recipients", [])),
    ("a recipient name missing a locale", drop_key("recipients.0.name.en")),
    ("no place to submit", set_key("where_to_submit", [])),
    (
        "several recipients without a recipient choice",
        set_key(
            "recipients", [VALID["recipients"][0], {**VALID["recipients"][0], "code": "other"}]
        ),
    ),
    (
        "a recipient choice with a single recipient",
        add_field({"name": "recipient", "kind": "choice"}, placeholder=False),
    ),
    (
        "a recipient field that isn't a choice",
        lambda spec: (
            spec["recipients"].append({**spec["recipients"][0], "code": "other"}),
            add_field({"name": "recipient", "kind": "user_text", "max_length": 50}, False)(spec),
        ),
    ),
    ("a decision source without its benefits", drop_key("sources.0.benefits")),
    (
        "a decision slot with a source that isn't a decision",
        lambda spec: spec["sources"].append({"object_type": "fact"}),
    ),
    # Templates.
    ("a field the template leaves out", both_templates("{grounds}", "")),
    ("a field twice in a template", both_templates("{grounds}", "{grounds} {grounds}")),
    ("an unknown placeholder", both_templates("{tone}", "{tone} {mood}")),
    ("no recipient in the letter", both_templates("{recipient}", "")),
    ("no benefit name in the letter", both_templates("{benefit_name} ", "")),
    ("a stray brace", both_templates("TEST", "TEST {")),
    ("an optional field sharing its line", both_templates("\n{own_words}", " {own_words}")),
    # Citations.
    ("a statute outside the corpus", set_key("required_citations.0.statute", "808/2019")),
    ("a malformed section key", set_key("required_citations.0.section", "§ 34")),
    (
        "a citation for a benefit no source takes",
        set_key("required_citations.0.benefit", "yleistuki"),
    ),
    ("a quote missing a language", drop_key("required_citations.0.quote.sv")),
    (
        "a repeated citation",
        lambda spec: spec["required_citations"].append(spec["required_citations"][0]),
    ),
    ("drafted text with nothing to cite", set_key("required_citations", [])),
    # Golden cases.
    ("a golden case in a language the spec lacks", set_key("golden_cases.0.language", "en")),
    ("a golden case without its source", set_key("golden_cases.0.document", None)),
    ("a golden choice of an unknown field", set_key("golden_cases.0.choices", {"mood": "plain"})),
    ("a golden choice of an unknown code", set_key("golden_cases.0.choices", {"tone": "loud"})),
]


@pytest.mark.parametrize(("reason", "change"), REFUSALS, ids=[r for r, _ in REFUSALS])
def test_a_spec_that_breaks_the_format_is_refused(
    tmp_path: Path, reason: str, change: Change
) -> None:
    write(tmp_path, changed(change))
    with pytest.raises(DraftSpecError):
        load_draft_specs(tmp_path)


def test_a_data_request_without_a_source_needs_no_benefit_or_document(tmp_path: Path) -> None:
    spec = changed(drop_key("benefit_names"))
    spec |= {"type": "data_request", "sources": [], "required_citations": []}
    spec["fields"] = [f for f in spec["fields"] if f["kind"] in {"user_text", "choice"}]
    spec["templates"] = {
        locale: "TEST {recipient}\n{own_words}\n{tone}\n" for locale in ("fi", "sv")
    }
    spec["golden_cases"] = [{"persona": "aleksi", "language": "fi", "choices": {"tone": "plain"}}]
    write(tmp_path, spec, "data_request.yaml")
    assert load_draft_specs(tmp_path)[DraftType.DATA_REQUEST].sources == ()


def test_a_slot_needs_a_source(tmp_path: Path) -> None:
    spec = changed(drop_key("benefit_names"))
    spec |= {"type": "data_request", "sources": []}
    both_templates("{benefit_name} ", "")(spec)
    spec["required_citations"][0].pop("benefit")
    spec["golden_cases"][0] |= {"document": None, "period_start": None}
    write(tmp_path, spec, "data_request.yaml")
    with pytest.raises(DraftSpecError):
        load_draft_specs(tmp_path)


def test_several_recipients_are_a_choice_whose_codes_they_are(tmp_path: Path) -> None:
    other = {"code": "other_board", "name": {"fi": "TEST", "sv": "TEST", "en": "TEST"}}
    spec = changed(add_field({"name": "recipient", "kind": "choice"}, placeholder=False))
    spec["recipients"].append(other)
    spec["golden_cases"][0]["choices"]["recipient"] = "other_board"
    write(tmp_path, spec)
    loaded = load_draft_specs(tmp_path)[DraftType.APPEAL]
    assert loaded.choice_codes(loaded.field("recipient")) == ("test_board", "other_board")


def test_a_file_that_isnt_a_draft_type_is_refused(tmp_path: Path) -> None:
    write(tmp_path, VALID, "complaint.yaml")
    with pytest.raises(DraftSpecError):
        load_draft_specs(tmp_path)


def test_a_spec_under_another_types_name_is_refused(tmp_path: Path) -> None:
    write(tmp_path, VALID, "change_report.yaml")
    with pytest.raises(DraftSpecError):
        load_draft_specs(tmp_path)


def test_a_file_that_isnt_yaml_is_refused(tmp_path: Path) -> None:
    (tmp_path / "appeal.yaml").write_text("type: [unclosed\n", encoding="utf-8")
    with pytest.raises(DraftSpecError):
        load_draft_specs(tmp_path)
