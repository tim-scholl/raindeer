"""GET /v1/catalog: the onboarding spec with types from the fact key registry, draft types,
and empty document and scenario types; a broken spec stops startup."""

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
from raindeer.domain.drafts import DraftType
from raindeer.domain.fact_keys import FACT_KEYS
from raindeer.queries import catalog
from raindeer.queries.catalog import CatalogError, load_catalog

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
    assert body["scenario_types"] == []
    assert body["draft_types"] == [{"code": code.value, "spec": None} for code in DraftType]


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


def test_a_missing_spec_is_refused(tmp_path: Path) -> None:
    with pytest.raises(CatalogError):
        load_catalog(tmp_path / "missing.yaml")


def test_a_broken_spec_stops_the_api_at_startup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "onboarding.yaml"
    path.write_text(SPEC_TEXT.replace("housing.type", "housing.kind"), encoding="utf-8")
    monkeypatch.setattr(catalog, "ONBOARDING_SPEC", path)
    settings = Settings(
        database_url="postgresql://test@localhost/unused_test",
        master_key=base64.b64encode(bytes(32)).decode(),
        oidc_issuer="http://issuer.test/realms/raindeer",
    )
    with pytest.raises(CatalogError):
        create_app(settings)
