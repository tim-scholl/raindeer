"""The agent eval's labelled claims (task 7.8, ADR-0024) against the recorded Finlex fixtures and
the personas' golden documents.

A `legal` claim cites sections in force on its `as_of`, each with words of its wording as the
evidence the label rests on; a `case` claim cites a persona's objects, its `as_of` theirs, and
every slot it uses is on the object it cites. The labels are spread so that the verifier's
`supported` precision means something. The loader's refusals are pinned on small files.
"""

from pathlib import Path

import pytest
from eval_agents_support import check_section, resolve

from raindeer.domain.claims import ClaimKind, ValueSlot
from raindeer.domain.kinds import Locale
from raindeer.evals.agents.claims import ClaimsError, Label, LabelledClaim, load_claims
from raindeer.evals.agents.refs import corpus_language

CLAIMS = load_claims()
# The phase criteria (docs/tasks/phase-7.md): at least 60 claims.
MINIMUM_CLAIMS = 60
# Enough of each kind and label that a verifier passing everything, or nothing, shows.
MINIMUM_PER_KIND = 20
MINIMUM_SUPPORTED = 25
MINIMUM_NOT_SUPPORTED = 10
MINIMUM_SWEDISH = 5


def by(kind: ClaimKind) -> list[LabelledClaim]:
    return [c for c in CLAIMS.claims if c.kind is kind]


# --- The set as a whole --------------------------------------------------------------------------


def test_the_set_has_at_least_sixty_claims_of_both_kinds() -> None:
    assert len(CLAIMS.claims) >= MINIMUM_CLAIMS
    for kind in (ClaimKind.LEGAL, ClaimKind.CASE):
        assert len(by(kind)) >= MINIMUM_PER_KIND, kind


def test_the_labels_are_spread_in_each_kind() -> None:
    labels = [c.label for c in CLAIMS.claims]
    assert labels.count(Label.SUPPORTED) >= MINIMUM_SUPPORTED
    assert labels.count(Label.PARTLY) >= MINIMUM_NOT_SUPPORTED
    assert labels.count(Label.UNSUPPORTED) >= MINIMUM_NOT_SUPPORTED
    for kind in (ClaimKind.LEGAL, ClaimKind.CASE):
        assert {c.label for c in by(kind)} == set(Label), kind


def test_claims_are_made_in_every_locale() -> None:
    languages = [c.language for c in CLAIMS.claims]
    assert set(languages) == set(Locale)
    assert languages.count(Locale.SV) >= MINIMUM_SWEDISH


def test_case_claims_use_slots() -> None:
    with_slots = [c for c in by(ClaimKind.CASE) if c.slots()]
    assert len(with_slots) >= len(by(ClaimKind.CASE)) // 2


# --- Each claim ----------------------------------------------------------------------------------


def legal_cases() -> list[tuple[LabelledClaim, int]]:
    return [(c, i) for c in by(ClaimKind.LEGAL) for i in range(len(c.sections))]


@pytest.mark.parametrize(
    "case", legal_cases(), ids=lambda case: f"{case[0].id}-{case[0].sections[case[1]].section}"
)
def test_legal_claim_cites_a_section_in_force_with_its_evidence(
    case: tuple[LabelledClaim, int],
) -> None:
    claim, index = case
    check_section(claim.sections[index], corpus_language(claim.language), claim.as_of)


@pytest.mark.parametrize("claim", by(ClaimKind.CASE), ids=lambda c: c.id)
def test_case_claim_cites_the_personas_objects_and_their_slots(claim: LabelledClaim) -> None:
    assert claim.persona is not None
    resolved = [resolve(claim.persona, ref) for ref in claim.objects]
    assert claim.as_of in {r.as_of for r in resolved}, claim.id
    for slot in claim.slots():
        assert any(r.has_slot(slot) for r in resolved), f"{claim.id}: {slot} isn't cited"


# --- The loader ----------------------------------------------------------------------------------

VALID = """\
version: "TEST"
claims:
  - id: c-01
    kind: legal
    language: fi
    as_of: 2026-09-01
    parts:
      - {type: text, text: TEST väite}
    sections:
      - {statute: 938/2014, section: "35", quote: TEST}
    label: supported
    reason: TEST reason
  - id: c-02
    kind: case
    persona: aleksi
    language: fi
    as_of: 2026-09-01
    parts:
      - {type: text, text: "TEST tuki on "}
      - {type: slot, slot: decision.amount}
    objects:
      - {type: decision, document: aleksi-housing-allowance-revised, period_start: 2026-09-01}
    label: partly
    reason: TEST reason
"""
SECTIONS = '    sections:\n      - {statute: 938/2014, section: "35", quote: TEST}\n'


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "claims.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_loader_reads_a_valid_file(tmp_path: Path) -> None:
    legal, case = load_claims(write(tmp_path, VALID)).claims
    assert (legal.kind, legal.label, legal.slots()) == (ClaimKind.LEGAL, Label.SUPPORTED, ())
    assert case.slots() == ("decision.amount",)
    assert isinstance(case.parts[1], ValueSlot)


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (("text: TEST väite", "text: TEST väite kolmekymmentä 30"), "digit"),
        (("label: supported", "label: true"), "label"),
        (("kind: legal", "kind: catalog"), "legal or case"),
        (("slot: decision.amount", "slot: decision.difference"), "unknown slots"),
        (("    persona: aleksi\n", ""), "persona"),
        (
            ("kind: legal\n    language", "kind: legal\n    persona: aleksi\n    language"),
            "persona",
        ),
        (("    objects:\n", SECTIONS + "    objects:\n"), "only objects"),
        ((SECTIONS, ""), "cites"),
        (("id: c-01", "id: claim-01"), "pattern"),
        (("    reason: TEST reason\n  - id: c-02", "  - id: c-02"), "reason"),
    ],
    ids=[
        "digit",
        "label",
        "catalog-kind",
        "unknown-slot",
        "case-without-persona",
        "legal-with-persona",
        "case-citing-sections",
        "legal-citing-nothing",
        "id",
        "no-reason",
    ],
)
def test_loader_refuses_malformed_files(
    tmp_path: Path, change: tuple[str, str], problem: str
) -> None:
    with pytest.raises(ClaimsError, match=problem):
        load_claims(write(tmp_path, VALID.replace(*change)))


def test_loader_refuses_a_slot_in_a_legal_claim(tmp_path: Path) -> None:
    text = VALID.replace(
        "      - {type: text, text: TEST väite}\n",
        "      - {type: text, text: TEST väite}\n      - {type: slot, slot: decision.amount}\n",
    )
    with pytest.raises(ClaimsError, match="slots"):
        load_claims(write(tmp_path, text))


def test_loader_refuses_a_section_cited_twice(tmp_path: Path) -> None:
    text = VALID.replace(SECTIONS, SECTIONS + SECTIONS.removeprefix("    sections:\n"))
    with pytest.raises(ClaimsError, match="cited twice"):
        load_claims(write(tmp_path, text))


def test_loader_refuses_an_id_used_twice(tmp_path: Path) -> None:
    with pytest.raises(ClaimsError, match="unique"):
        load_claims(write(tmp_path, VALID.replace("id: c-02", "id: c-01")))


def test_loader_reports_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ClaimsError, match="cannot read"):
        load_claims(tmp_path / "missing.yaml")
