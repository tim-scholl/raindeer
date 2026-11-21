"""The persona files the seed command reads (task 7.2): five TEST personas, each with every golden
document of its persona, in arrival order, and onboarding answers the command accepts."""

from pathlib import Path

import pytest

from raindeer.domain.kinds import DocumentType, Locale
from raindeer.evals.documents.golden import load_golden
from raindeer.evals.documents.paths import GOLDEN_DIR
from raindeer.evals.seed import (
    PERSONAS,
    PERSONAS_DIR,
    PersonaError,
    load_late_stage,
    load_persona,
    persona_for,
)

GOLDEN = load_golden(GOLDEN_DIR)


def test_the_five_personas_have_files() -> None:
    assert PERSONAS == ("aleksi", "sanna", "jari", "mikael", "iida")
    assert sorted(p.stem for p in PERSONAS_DIR.glob("*.yaml")) == sorted(PERSONAS)


@pytest.mark.parametrize("name", PERSONAS)
def test_a_persona_loads_every_golden_document_of_its_own_in_arrival_order(name: str) -> None:
    persona = load_persona(name)
    assert persona.persona == name and persona.test is True
    assert set(persona.documents) == {d.id for d in GOLDEN.values() if d.persona == name}
    received = [GOLDEN[d].received for d in persona.documents]
    assert received == sorted(received)
    assert persona.seeded_on > received[-1]
    assert "TEST" in (PERSONAS_DIR / f"{name}.yaml").read_text(encoding="utf-8")


@pytest.mark.parametrize("name", PERSONAS)
def test_untracked_deadlines_name_kela_letters_of_the_persona(name: str) -> None:
    persona = load_persona(name)
    for document_id in persona.untracked_deadlines:
        assert document_id in persona.documents
        assert GOLDEN[document_id].type is DocumentType.KELA_DECISION


def test_mikael_is_seeded_in_swedish() -> None:
    assert load_persona("mikael").locale.value == "sv"
    assert {load_persona(n).locale.value for n in PERSONAS if n != "mikael"} == {"fi"}


def _write(directory: Path, body: str) -> None:
    (directory / "aleksi.yaml").write_text(body, encoding="utf-8")


_VALID = """\
test: true
persona: aleksi
locale: fi
seeded_on: 2026-10-04
onboarding:
  - {key: household.adults, value: {type: integer, value: 1}}
documents: [aleksi-yleistuki, aleksi-housing-allowance-revised]
untracked_deadlines: []
"""


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (("test: true", "test: false"), "test"),
        (("persona: aleksi", "persona: sanna"), "file name"),
        (("aleksi-yleistuki,", "sanna-housing-allowance,"), "another persona"),
        (("aleksi-yleistuki,", "aleksi-nothing,"), "no golden document"),
        (
            (
                "[aleksi-yleistuki, aleksi-housing-allowance-revised]",
                "[aleksi-housing-allowance-revised, aleksi-yleistuki]",
            ),
            "arrival order",
        ),
        (("seeded_on: 2026-10-04", "seeded_on: 2026-09-17"), "seeded_on"),
        (("untracked_deadlines: []", "untracked_deadlines: [aleksi-payslip-2026-08]"), "untracked"),
        (("value: {type: integer, value: 1}", "value: {type: money, value: 1}"), "onboarding"),
        (
            ("documents: [aleksi-yleistuki,", "documents: [aleksi-yleistuki, aleksi-yleistuki,"),
            "twice",
        ),
    ],
)
def test_a_broken_persona_file_is_refused(
    tmp_path: Path, change: tuple[str, str], message: str
) -> None:
    old, new = change
    assert old in _VALID
    _write(tmp_path, _VALID.replace(old, new))
    with pytest.raises(PersonaError, match=message):
        load_persona("aleksi", tmp_path)


def test_the_valid_sample_loads(tmp_path: Path) -> None:
    _write(tmp_path, _VALID)
    assert load_persona("aleksi", tmp_path).documents[-1] == "aleksi-housing-allowance-revised"


def test_a_persona_can_be_seeded_in_another_language() -> None:
    jari = load_persona("jari")
    english = persona_for("jari", locale=Locale.EN)
    assert english.locale is Locale.EN
    assert english.model_copy(update={"locale": jari.locale}) == jari
    assert persona_for("jari") == jari
    assert persona_for("aleksi", late=True) == load_late_stage("aleksi")
