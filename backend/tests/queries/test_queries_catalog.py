"""GET /v1/catalog: the onboarding spec with types from the fact key registry, draft types with
their specs where they have one (task 7.9), scenario types with theirs (task 6.9) and empty
document types; a broken spec stops startup."""

import base64
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
import pytest
import yaml
from query_support import register

from raindeer.api.app import create_app
from raindeer.commands._framework import CommandServices
from raindeer.config import Settings
from raindeer.domain.drafts import DraftFieldKind, DraftType
from raindeer.domain.fact_keys import FACT_KEYS
from raindeer.domain.kinds import ScenarioType
from raindeer.domain.scenarios import InputKind
from raindeer.drafts import catalog as drafts_catalog
from raindeer.drafts.catalog import load_draft_specs
from raindeer.queries import catalog
from raindeer.queries.catalog import CatalogError, load_catalog
from raindeer.scenarios import catalog as scenarios_catalog
from raindeer.scenarios.catalog import load_scenario_specs

SPEC_TEXT = catalog.ONBOARDING_SPEC.read_text(encoding="utf-8")


@pytest.fixture
async def body(
    services: CommandServices, sign_in: Callable[[UUID], None], client: httpx.AsyncClient
) -> Any:
    sign_in(await register(services))
    response = await client.get("/v1/catalog")
    assert response.status_code == 200
    return response.json()


def test_the_catalog_file_is_the_repositorys_onboarding_spec() -> None:
    assert catalog.ONBOARDING_SPEC.parts[-3:] == ("docs", "catalog", "onboarding.yaml")


def test_types_without_specs(body: Any) -> None:
    assert body["document_types"] == []
    specified = load_draft_specs()
    assert [entry["code"] for entry in body["draft_types"]] == [code.value for code in DraftType]
    for entry in body["draft_types"]:
        assert (entry["spec"] is None) == (entry["code"] not in specified), entry["code"]


def test_the_four_scenario_types_are_listed_with_their_inputs(body: Any) -> None:
    served = {entry["code"]: entry["spec"] for entry in body["scenario_types"]}
    assert list(served) == [t.value for t in ScenarioType]
    assert all(view is not None for view in served.values())
    specs = load_scenario_specs()
    for code, view in served.items():
        spec = specs[ScenarioType(code)]
        assert view["version"] == spec.version
        assert [i["name"] for i in view["inputs"]] == [i.name for i in spec.inputs]
        assert [i["kind"] for i in view["inputs"]] == [i.kind.value for i in spec.inputs]
        assert [w["code"] for w in view["what_changes"]] == [w.code for w in spec.what_changes]
        assert view["confirm_fact_keys"] == list(spec.on_confirm.facts)


def test_an_input_carries_its_limits_and_the_fact_key_of_its_default(body: Any) -> None:
    (view,) = [e["spec"] for e in body["scenario_types"] if e["code"] == ScenarioType.TAKE_JOB]
    inputs = {i["name"]: i for i in view["inputs"]}
    assert inputs["gross_monthly_pay"] == {
        "name": "gross_monthly_pay",
        "kind": InputKind.MONEY,
        "required": True,
        "default_fact_key": "income.earned_monthly_gross",
        "minimum": 1,
        "maximum": 20000,
        "min_offset": None,
        "max_offset": None,
        "codes": None,
    }
    assert inputs["start_month"]["min_offset"] == 0
    assert inputs["start_month"]["max_offset"] == 3
    assert inputs["duration"]["codes"] == [
        "one_month",
        "three_months",
        "six_months",
        "until_further_notice",
    ]
    assert inputs["replaces_current_job"]["default_fact_key"] is None


def test_what_changes_items_carry_their_source_and_benefits_but_no_texts(body: Any) -> None:
    (view,) = [
        e["spec"] for e in body["scenario_types"] if e["code"] == ScenarioType.MOVE_OR_RENT_CHANGE
    ]
    items = {w["code"]: w for w in view["what_changes"]}
    assert items["benefit_amounts"] == {
        "code": "benefit_amounts",
        "kind": "calculated",
        "benefits": [],
        "input": None,
        "equals": None,
        "source": None,
    }
    assert items["report_housing_change_to_kela_housing_allowance"] == {
        "code": "report_housing_change_to_kela_housing_allowance",
        "kind": "your_action",
        "benefits": ["housing_allowance"],
        "input": "moves",
        "equals": True,
        "source": {"statute_id": "938/2014", "section_key": "20"},
    }
    assert "golden_cases" not in str(view)
    assert "text_en" not in str(view)
    assert "Tell Kela" not in str(view)


def test_draft_specs_are_served_without_their_texts(body: Any) -> None:
    specs = load_draft_specs()
    served = {entry["code"]: entry["spec"] for entry in body["draft_types"] if entry["spec"]}
    assert set(served) == set(specs)
    for code, view in served.items():
        spec = specs[DraftType(code)]
        assert view["version"] == spec.version
        assert view["languages"] == list(spec.languages)
        assert view["recipient_codes"] == [r.code for r in spec.recipients]
        assert view["submit_to_codes"] == [s.code for s in spec.where_to_submit]
        assert [f["name"] for f in view["fields"]] == [f.name for f in spec.fields]
        assert len(view["required_citations"]) == len(spec.required_citations)
    assert "templates" not in str(served) and "golden_cases" not in str(served)
    assert "VALITUS" not in str(served)


def test_an_appeal_spec_names_its_route_and_its_citations_by_benefit(body: Any) -> None:
    (view,) = [e["spec"] for e in body["draft_types"] if e["code"] == DraftType.APPEAL]
    assert view["sources"] == [
        {
            "object_type": "decision",
            "appeal_type": "appeal",
            "benefits": ["housing_allowance", "yleistuki"],
        }
    ]
    assert {"statute_id": "48/2026", "section_key": "36", "benefit": "yleistuki"} in view[
        "required_citations"
    ]


def test_the_recipient_choice_takes_the_recipients_as_codes(body: Any) -> None:
    (view,) = [e["spec"] for e in body["draft_types"] if e["code"] == DraftType.DATA_REQUEST]
    (recipient,) = [f for f in view["fields"] if f["name"] == "recipient"]
    assert recipient["kind"] == DraftFieldKind.CHOICE
    assert recipient["codes"] == view["recipient_codes"]
    for field in view["fields"]:
        assert (field["codes"] is None) == (field["kind"] != DraftFieldKind.CHOICE)


def test_onboarding_follows_the_spec_file(body: Any) -> None:
    spec = yaml.safe_load(SPEC_TEXT)
    onboarding = body["onboarding"]

    assert onboarding["version"] == spec["version"]
    assert [
        (section["id"], [q["id"] for q in section["questions"]])
        for section in onboarding["sections"]
    ] == [(section["id"], [q["id"] for q in section["questions"]]) for section in spec["sections"]]
    served = [q for s in onboarding["sections"] for q in s["questions"]]
    written = [q for s in spec["sections"] for q in s["questions"]]
    for question, source in zip(served, written, strict=True):
        assert question["fact_key"] == source["fact_key"]
        assert question["required"] == source["required"]
        assert question["show_if"] == source.get("show_if")


def test_types_units_and_codes_come_from_the_registry(body: Any) -> None:
    for section in body["onboarding"]["sections"]:
        for question in section["questions"]:
            key = FACT_KEYS[question["fact_key"]]
            assert question["value_type"] == key.value_type.value
            assert question["unit"] == (None if key.unit is None else key.unit.value)
            expected = None if key.codes is None else sorted(key.codes)
            assert question["codes"] == expected


def test_a_question_with_a_condition(body: Any) -> None:
    questions = {q["id"]: q for s in body["onboarding"]["sections"] for q in s["questions"]}
    assert questions["housing_rent"] == {
        "id": "housing_rent",
        "fact_key": "housing.rent_monthly",
        "required": True,
        "show_if": {
            "fact_key": "housing.type",
            "in": ["rental", "right_of_occupancy", "subtenant", "other"],
        },
        "value_type": "money",
        "unit": "eur_per_month",
        "codes": None,
    }
    assert questions["expenses_amount"]["show_if"] == {
        "fact_key": "expenses.large_recent_kind",
        "answered": True,
    }


def test_review_texts_are_not_served(body: Any) -> None:
    assert "text_en" not in str(body) and "help_en" not in str(body)
    assert "How much do you pay in rent" not in str(body)


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (lambda text: text.replace("housing.rent_monthly", "housing.rent"), "unknown key"),
        (lambda text: text.replace("required: true", "requird: true", 1), "unknown field"),
        (lambda text: text.replace("type: onboarding", "type: drafts"), "wrong type"),
        (lambda text: text.replace("answered: true", "answered: false"), "bad condition"),
        (lambda text: text.replace("in: [rental,", "in: [rentl,"), "misspelt condition code"),
        (
            lambda text: text.replace(
                "fact_key: housing.type\n          in:",
                "fact_key: housing.rent_monthly\n          in:",
            ),
            "condition codes on a key without codes",
        ),
        (lambda text: text + "\n  - [unclosed\n", "not YAML"),
    ],
)
def test_a_broken_spec_is_refused(
    tmp_path: Path, change: Callable[[str], str], reason: str
) -> None:
    path = tmp_path / "onboarding.yaml"
    path.write_text(change(SPEC_TEXT), encoding="utf-8")
    with pytest.raises(CatalogError):
        load_catalog(path)


def test_a_broken_draft_spec_is_refused(tmp_path: Path) -> None:
    text = (drafts_catalog.DRAFT_SPECS_DIR / "appeal.yaml").read_text(encoding="utf-8")
    (tmp_path / "appeal.yaml").write_text(text.replace("appeal_type: appeal", "appeal_type: x"))
    with pytest.raises(CatalogError):
        load_catalog(drafts_dir=tmp_path)


def test_a_broken_scenario_spec_is_refused(tmp_path: Path) -> None:
    text = (scenarios_catalog.SCENARIO_SPECS_DIR / "take_job.yaml").read_text(encoding="utf-8")
    (tmp_path / "take_job.yaml").write_text(
        text.replace("income.earned_monthly_gross", "income.pay")
    )
    with pytest.raises(CatalogError):
        load_catalog(scenarios_dir=tmp_path)


def test_a_missing_spec_is_refused(tmp_path: Path) -> None:
    with pytest.raises(CatalogError):
        load_catalog(tmp_path / "missing.yaml")


@pytest.mark.parametrize("broken", ["onboarding", "draft", "scenario"])
def test_a_broken_spec_stops_the_api_at_startup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, broken: str
) -> None:
    if broken == "onboarding":
        path = tmp_path / "onboarding.yaml"
        path.write_text(SPEC_TEXT.replace("housing.type", "housing.kind"), encoding="utf-8")
        monkeypatch.setattr(catalog, "ONBOARDING_SPEC", path)
    elif broken == "draft":
        (tmp_path / "complaint.yaml").write_text("type: complaint\n", encoding="utf-8")
        monkeypatch.setattr(drafts_catalog, "DRAFT_SPECS_DIR", tmp_path)
    else:
        (tmp_path / "retire.yaml").write_text("type: retire\n", encoding="utf-8")
        monkeypatch.setattr(scenarios_catalog, "SCENARIO_SPECS_DIR", tmp_path)
    settings = Settings(
        database_url="postgresql://test@localhost/unused_test",
        master_key=base64.b64encode(bytes(32)).decode(),
        oidc_issuer="http://issuer.test/realms/raindeer",
    )
    with pytest.raises(CatalogError):
        create_app(settings)
