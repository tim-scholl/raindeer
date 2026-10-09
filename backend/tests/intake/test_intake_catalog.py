"""docs/catalog/documents: each spec agrees with its extraction model and the fact key registry."""

import copy
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import BaseModel, create_model

from raindeer.domain.base import DomainModel
from raindeer.domain.extraction import EXTRACTION_MODELS
from raindeer.domain.extraction.common import FieldKind
from raindeer.domain.extraction.incomes_register_extract import IncomeType
from raindeer.domain.kinds import DecisionField, DocumentType
from raindeer.intake.catalog import (
    DOCUMENT_SPECS_DIR,
    DocumentSpec,
    DocumentSpecError,
    load_document_specs,
    model_field_tree,
    spec_problems,
)

# The fact each field feeds; changing a mapping means changing this table on purpose.
EXPECTED_FACTS = {
    DocumentType.KELA_DECISION: set(),
    DocumentType.INCOMES_REGISTER_EXTRACT: {
        ("entries[].gross", "income.earned_monthly_gross"),
        ("entries[].gross", "income.other_monthly"),
    },
    DocumentType.PAYSLIP: {("gross", "income.earned_monthly_gross")},
    DocumentType.RENTAL_AGREEMENT: {
        ("rent_monthly", "housing.rent_monthly"),
        ("utilities_monthly", "housing.utilities_monthly"),
    },
    DocumentType.INVOICE: {
        ("amount_due", "expenses.large_recent_amount"),
        ("category", "expenses.large_recent_kind"),
    },
}


def _raw(document_type: DocumentType) -> dict[str, Any]:
    loaded = yaml.safe_load((DOCUMENT_SPECS_DIR / f"{document_type}.yaml").read_text("utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def _problems(raw: dict[str, Any], model: type[BaseModel] | None = None) -> list[str]:
    spec = DocumentSpec.model_validate(raw)
    return spec_problems(spec, model or EXTRACTION_MODELS[spec.type])


def _field(raw: dict[str, Any], path: str) -> dict[str, Any]:
    """The spec entry for a dotted path (`[]` marks list items), for mutating it."""
    fields: list[dict[str, Any]] = raw["fields"]
    entry: dict[str, Any] = {}
    for name in path.replace("[]", "").split("."):
        entry = next(f for f in fields if f["name"] == name)
        fields = entry.get("fields", [])
    return entry


def _without(model: type[BaseModel], removed: str) -> type[BaseModel]:
    fields: dict[str, Any] = {
        name: (info.annotation, ...) for name, info in model.model_fields.items() if name != removed
    }
    return create_model(f"{model.__name__}Mutated", __base__=DomainModel, **fields)


def test_every_extracted_type_has_a_spec_that_agrees() -> None:
    specs = load_document_specs()
    assert set(specs) == set(EXTRACTION_MODELS)
    for document_type, spec in specs.items():
        assert spec.type is document_type
        assert spec_problems(spec, EXTRACTION_MODELS[document_type]) == []


@pytest.mark.parametrize("document_type", sorted(EXTRACTION_MODELS))
def test_specs_map_exactly_the_reviewed_facts(document_type: DocumentType) -> None:
    spec = load_document_specs()[document_type]
    mapped = {
        (path, fact.key) for path, field in spec.flat_fields().items() for fact in field.facts
    }
    assert mapped == EXPECTED_FACTS[document_type]


def test_kela_decision_fields_are_the_decision_fields() -> None:
    # Shared fields plus one row per period: every row becomes one proposed Decision.
    tree = model_field_tree(EXTRACTION_MODELS[DocumentType.KELA_DECISION])
    top = {path for path in tree if "." not in path and "[]" not in path} - {"periods"}
    rows = {path.removeprefix("periods[].") for path in tree if path.startswith("periods[].")}
    assert top | rows == {field.value for field in DecisionField}
    assert not top & rows
    assert tree["periods"].kind is FieldKind.LIST


@pytest.mark.parametrize("document_type", sorted(EXTRACTION_MODELS))
def test_model_leaves_are_required_and_nullable(document_type: DocumentType) -> None:
    for path, field in model_field_tree(EXTRACTION_MODELS[document_type]).items():
        assert field.required, path
        container = field.kind in {FieldKind.OBJECT, FieldKind.LIST, FieldKind.TEXT_LIST}
        assert field.nullable is not container, path


@pytest.mark.parametrize("document_type", sorted(EXTRACTION_MODELS))
def test_removing_a_field_from_the_spec_is_found(document_type: DocumentType) -> None:
    raw = _raw(document_type)
    removed = raw["fields"].pop()
    problems = _problems(raw)
    assert any(removed["name"] in problem for problem in problems), problems


@pytest.mark.parametrize("document_type", sorted(EXTRACTION_MODELS))
def test_removing_a_field_from_the_model_is_found(document_type: DocumentType) -> None:
    model = EXTRACTION_MODELS[document_type]
    removed = next(iter(model.model_fields))
    problems = _problems(_raw(document_type), _without(model, removed))
    assert any(removed in problem for problem in problems), problems


def test_a_nested_field_missing_from_the_spec_is_found() -> None:
    raw = _raw(DocumentType.KELA_DECISION)
    periods = _field(raw, "periods")
    periods["fields"] = [f for f in periods["fields"] if f["name"] != "amount"]
    assert any("periods[].amount" in p for p in _problems(raw))


def test_a_wrong_kind_is_found() -> None:
    raw = _raw(DocumentType.PAYSLIP)
    _field(raw, "payment_date")["type"] = "text"
    assert any("payment_date" in p for p in _problems(raw))


def test_codes_must_match_the_enum() -> None:
    raw = _raw(DocumentType.KELA_DECISION)
    del _field(raw, "appeal.type")["codes"]["appeal"]
    assert any("appeal.type" in p for p in _problems(raw))


def test_a_critical_code_needs_grounding_terms() -> None:
    raw = _raw(DocumentType.KELA_DECISION)
    _field(raw, "appeal.type")["codes"]["appeal"] = []
    assert any("terms" in p for p in _problems(raw))


FROM_START = {"valid_from": "start_date"}


@pytest.mark.parametrize(
    ("path", "key", "validity", "expected"),
    [
        ("rent_monthly", "housing.rent_money", FROM_START, "unknown"),
        ("start_date", "housing.rent_monthly", FROM_START, "expects"),
        ("rent_monthly", "income.other_monthly", FROM_START, "needs month_of"),
        ("rent_monthly", "housing.rent_monthly", {"month_of": "start_date"}, "needs valid_from"),
        ("rent_monthly", "housing.rent_monthly", {"valid_from": "deposit"}, "deposit"),
        ("rent_monthly", "housing.rent_monthly", {"valid_from": "moved_in"}, "moved_in"),
    ],
)
def test_fact_mappings_are_checked(
    path: str, key: str, validity: dict[str, str], expected: str
) -> None:
    raw = _raw(DocumentType.RENTAL_AGREEMENT)
    _field(raw, path)["facts"] = [{"key": key, **validity}]
    problems = _problems(raw)
    assert any(expected in p for p in problems), problems


def test_a_mapped_code_must_be_allowed_for_the_key() -> None:
    raw = _raw(DocumentType.INVOICE)
    _field(raw, "category")["facts"] = [{"key": "housing.type", "valid_from": "invoice_date"}]
    assert any("housing.type" in p for p in _problems(raw))


def test_a_list_field_feeds_a_fact_only_summed_per_month() -> None:
    raw = _raw(DocumentType.INCOMES_REGISTER_EXTRACT)
    for fact in _field(raw, "entries[].gross")["facts"]:
        del fact["aggregate"]
    assert any("aggregate sum and month_of" in p for p in _problems(raw))

    raw = _raw(DocumentType.INCOMES_REGISTER_EXTRACT)
    _field(raw, "entries[].gross")["facts"][0]["month_of"] = "reporting_period"
    assert any("reporting_period isn't a date field" in p for p in _problems(raw))


def test_a_list_field_takes_its_month_from_the_same_item() -> None:
    raw = _raw(DocumentType.PAYSLIP)
    fact = {"key": "income.other_monthly", "month_of": "payment_date", "aggregate": "sum"}
    _field(raw, "deductions[].amount")["facts"] = [fact]
    assert any("same list item" in p for p in _problems(raw))


def test_aggregate_applies_only_inside_a_list() -> None:
    raw = _raw(DocumentType.PAYSLIP)
    _field(raw, "gross")["facts"][0]["aggregate"] = "sum"
    assert any("only to fields in a list" in p for p in _problems(raw))


def test_a_filter_must_name_codes_of_its_field() -> None:
    raw = _raw(DocumentType.INCOMES_REGISTER_EXTRACT)
    _field(raw, "entries[].gross")["facts"][0]["where"]["in"] = ["salary"]
    assert any("salary" in p for p in _problems(raw))


@pytest.mark.parametrize(
    ("where_field", "expected"),
    [
        ("entries[].payer", "isn't a code field"),
        ("reporting_period", "isn't a code field"),
    ],
)
def test_a_filter_must_be_a_code_of_the_same_item(where_field: str, expected: str) -> None:
    raw = _raw(DocumentType.INCOMES_REGISTER_EXTRACT)
    _field(raw, "entries[].gross")["facts"][0]["where"]["field"] = where_field
    assert any(expected in p for p in _problems(raw))


def _with_second_list(raw: dict[str, Any]) -> dict[str, Any]:
    """A spec field list the model doesn't have, to reach the cross-list checks."""
    raw["fields"].append(
        {
            "name": "notes",
            "type": "list",
            "description": "A second list.",
            "fields": [
                {"name": "kind", "type": "code", "description": "x", "codes": {"wages": []}},
                {"name": "day", "type": "date", "description": "x"},
            ],
        }
    )
    return raw


def test_a_filter_from_another_list_is_found() -> None:
    raw = _with_second_list(_raw(DocumentType.INCOMES_REGISTER_EXTRACT))
    _field(raw, "entries[].gross")["facts"][0]["where"]["field"] = "notes[].kind"
    # The spec's extra list isn't in the model, so pass a model that has it.
    assert any("is in another list" in p for p in spec_problems_with_notes(raw))


def test_a_rule_over_two_lists_is_found() -> None:
    raw = _with_second_list(_raw(DocumentType.INCOMES_REGISTER_EXTRACT))
    raw["rules"].append(
        {"rule": "date_order", "earlier": "entries[].payment_date", "later": "notes[].day"}
    )
    assert any("more than one list" in p for p in spec_problems_with_notes(raw))


def spec_problems_with_notes(raw: dict[str, Any]) -> list[str]:
    class Note(DomainModel):
        kind: IncomeType | None
        day: date | None

    base = EXTRACTION_MODELS[DocumentType.INCOMES_REGISTER_EXTRACT]
    fields: dict[str, Any] = {n: (i.annotation, ...) for n, i in base.model_fields.items()}
    fields["notes"] = (tuple[Note, ...], ...)
    model = create_model("WithNotes", __base__=DomainModel, **fields)
    return _problems(raw, model)


def test_one_field_feeding_two_facts_needs_disjoint_filters() -> None:
    raw = _raw(DocumentType.INCOMES_REGISTER_EXTRACT)
    _field(raw, "entries[].gross")["facts"][1]["where"]["in"] = ["wages", "benefit"]
    assert any("overlap on ['wages']" in p for p in _problems(raw))

    raw = _raw(DocumentType.INCOMES_REGISTER_EXTRACT)
    del _field(raw, "entries[].gross")["facts"][1]["where"]
    assert any("each need a where filter" in p for p in _problems(raw))


@pytest.mark.parametrize(
    ("document_type", "path"),
    [
        (DocumentType.INVOICE, "category"),
        (DocumentType.INVOICE, "invoice_date"),
        (DocumentType.RENTAL_AGREEMENT, "end_date"),
        (DocumentType.INCOMES_REGISTER_EXTRACT, "entries[].income_type"),
        (DocumentType.PAYSLIP, "payment_date"),
    ],
)
def test_what_feeds_a_fact_must_be_critical(document_type: DocumentType, path: str) -> None:
    # The value, its validity dates and its filter are all grounded before a fact is proposed.
    raw = _raw(document_type)
    _field(raw, path)["critical"] = False
    assert any(f"{path} feeds" in p and "isn't critical" in p for p in _problems(raw))


def test_a_repeated_field_name_is_refused() -> None:
    raw = _raw(DocumentType.PAYSLIP)
    raw["fields"].append({"name": "gross", "type": "money", "description": "Again."})
    with pytest.raises(ValueError, match="repeat"):
        DocumentSpec.model_validate(raw)

    raw = _raw(DocumentType.PAYSLIP)
    deductions = _field(raw, "deductions")
    deductions["fields"].append({"name": "amount", "type": "money", "description": "Again."})
    with pytest.raises(ValueError, match="repeat"):
        DocumentSpec.model_validate(raw)


def test_hints_are_needed_in_both_languages() -> None:
    raw = _raw(DocumentType.PAYSLIP)
    raw["hints"]["sv"] = []
    with pytest.raises(ValueError):
        DocumentSpec.model_validate(raw)


@pytest.mark.parametrize(
    ("rule", "expected"),
    [
        ({"rule": "amount_range", "field": "bonus", "min_cents": 0, "max_cents": 1}, "bonus"),
        (
            {"rule": "amount_range", "field": "payment_date", "min_cents": 0, "max_cents": 1},
            "money",
        ),
        ({"rule": "date_order", "earlier": "pay_period", "later": "payment_date"}, "date"),
        ({"rule": "sum_equals", "total": "net", "plus": ["gross"], "minus": ["tax"]}, "tax"),
        (
            {"rule": "date_within", "field": "deductions[].kind", "period": "pay_period"},
            "deductions[].kind is code",
        ),
    ],
)
def test_rules_must_refer_to_fields_of_the_right_kind(rule: dict[str, Any], expected: str) -> None:
    raw = _raw(DocumentType.PAYSLIP)
    raw["rules"].append(rule)
    problems = _problems(raw)
    assert any(expected in p for p in problems), problems


def test_an_unknown_rule_kind_is_refused() -> None:
    raw = _raw(DocumentType.PAYSLIP)
    raw["rules"].append({"rule": "looks_plausible", "field": "gross"})
    with pytest.raises(ValueError):
        DocumentSpec.model_validate(raw)


def _write_specs(directory: Path, raws: dict[str, Any]) -> None:
    for name, raw in raws.items():
        (directory / f"{name}.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")


def test_the_loader_refuses_a_broken_spec(tmp_path: Path) -> None:
    raws = {str(t): _raw(t) for t in EXTRACTION_MODELS}
    broken = copy.deepcopy(raws)
    broken["payslip"]["fields"].pop()
    _write_specs(tmp_path, broken)
    with pytest.raises(DocumentSpecError, match="payslip"):
        load_document_specs(tmp_path)


def test_the_loader_refuses_a_missing_or_extra_spec(tmp_path: Path) -> None:
    raws = {str(t): _raw(t) for t in EXTRACTION_MODELS}
    _write_specs(tmp_path, {**raws, "receipt": raws["invoice"]})
    with pytest.raises(DocumentSpecError, match="receipt"):
        load_document_specs(tmp_path)

    (tmp_path / "receipt.yaml").unlink()
    (tmp_path / "invoice.yaml").unlink()
    with pytest.raises(DocumentSpecError, match="invoice"):
        load_document_specs(tmp_path)


def test_the_loader_refuses_a_spec_of_another_type(tmp_path: Path) -> None:
    raws = {str(t): _raw(t) for t in EXTRACTION_MODELS}
    raws["invoice"]["type"] = "payslip"
    _write_specs(tmp_path, raws)
    with pytest.raises(DocumentSpecError, match="invoice"):
        load_document_specs(tmp_path)


def test_kela_fields_behind_deadlines_and_superseding_are_critical() -> None:
    # Owner, 2026-10-09: phase 4 computes service dates from the delivery method, and
    # superseding matches decisions by benefit; a model's guess must not reach either.
    fields = load_document_specs()[DocumentType.KELA_DECISION].flat_fields()
    assert fields["delivery_method"].critical
    assert fields["benefit"].critical
