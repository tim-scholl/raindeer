"""docs/catalog/onboarding.yaml asks only for facts that `answer_onboarding` accepts."""

from pathlib import Path
from typing import Any

import pytest
import yaml

from raindeer.commands.answer_onboarding import OnboardingAnswer
from raindeer.domain.fact_keys import FACT_KEYS, FactKeySpec
from raindeer.domain.values import FactValueType

SPEC_PATH = Path(__file__).resolve().parents[3] / "docs" / "catalog" / "onboarding.yaml"
# The sections task 1.6 names, in interview order; each is also a fact key category.
SECTIONS = ["household", "housing", "situation", "benefits", "expenses"]
QUESTION_FIELDS = {"id", "fact_key", "required", "show_if", "text_en", "help_en"}
# Registered keys the interview doesn't ask for: the task's five sections have none for income,
# and the other adults' income is set by a household change scenario (ADR-0029); the study aid's
# months are entered on the Benefits card (phase 12, D9).
NOT_ASKED = {
    "income.earned_monthly_gross",
    "income.other_monthly",
    "household.others_income_monthly_gross",
    "benefits.study_aid_monthly",
}


@pytest.fixture(scope="module")
def spec() -> dict[str, Any]:
    loaded = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def _questions(spec: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    return [
        (section["id"], question)
        for section in spec["sections"]
        for question in section["questions"]
    ]


def _sample_value(key: FactKeySpec) -> dict[str, Any]:
    """Any value `answer_onboarding` would accept for this key."""
    samples: dict[FactValueType, Any] = {
        FactValueType.MONEY: {"cents": 100},
        FactValueType.INTEGER: 1,
        FactValueType.BOOLEAN: True,
        FactValueType.DATE: "2026-04-01",
        FactValueType.CODE: sorted(key.codes)[0] if key.codes else "837",
    }
    return {"type": key.value_type.value, "value": samples[key.value_type]}


def test_spec_is_the_onboarding_type_with_the_planned_sections(spec: dict[str, Any]) -> None:
    assert (spec["type"], spec["version"]) == ("onboarding", 1)
    assert [section["id"] for section in spec["sections"]] == SECTIONS
    assert all(section["questions"] for section in spec["sections"])


def test_questions_are_well_formed(spec: dict[str, Any]) -> None:
    questions = _questions(spec)
    ids = [question["id"] for _, question in questions]
    assert len(set(ids)) == len(ids)
    for _, question in questions:
        assert set(question) <= QUESTION_FIELDS, question["id"]
        assert {"id", "fact_key", "required", "text_en"} <= set(question), question["id"]
        assert isinstance(question["required"], bool), question["id"]
        assert question["text_en"].strip(), question["id"]


def test_every_question_maps_to_a_key_the_command_accepts(spec: dict[str, Any]) -> None:
    for section, question in _questions(spec):
        key = FACT_KEYS[question["fact_key"]]
        assert key.category.value == section, question["id"]
        OnboardingAnswer.model_validate({"key": key.key, "value": _sample_value(key)})


def test_each_key_is_asked_once_and_the_rest_is_a_known_list(spec: dict[str, Any]) -> None:
    asked = [question["fact_key"] for _, question in _questions(spec)]
    assert len(set(asked)) == len(asked)
    assert set(FACT_KEYS) - set(asked) == NOT_ASKED


def test_conditions_refer_to_earlier_questions_and_allowed_codes(spec: dict[str, Any]) -> None:
    seen: set[str] = set()
    conditional = 0
    for _, question in _questions(spec):
        condition = question.get("show_if")
        if condition is not None:
            conditional += 1
            assert condition["fact_key"] in seen, question["id"]
            operators = set(condition) - {"fact_key"}
            assert operators in ({"in"}, {"answered"}), question["id"]
            if "in" in condition:
                codes = FACT_KEYS[condition["fact_key"]].codes
                assert codes is not None and set(condition["in"]) <= codes, question["id"]
            else:
                assert condition["answered"] is True, question["id"]
        seen.add(question["fact_key"])
    assert conditional == 2
