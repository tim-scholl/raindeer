"""The referral catalog, `docs/catalog/referrals.yaml` (ADR-0023, ADR-0024, task 7.8).

The catalog loads with the organisations the task names, and the referral in the API examples is
one of its codes. The loader's refusals are pinned on small files.
"""

import json
import re
from pathlib import Path

import pytest

from raindeer.agents.chat import route_prompt
from raindeer.agents.referrals import REFERRALS_FILE, ReferralsError, load_referrals
from raindeer.domain.kinds import Locale

CATALOG = load_referrals()
EXAMPLES_DIR = Path(__file__).resolve().parents[3] / "docs" / "api" / "examples"
# The organisations the task names, by code: social ombudsman, legal aid, debt advice, unions.
NAMED_IN_THE_TASK = {"social_ombudsman", "legal_aid", "debt_advice", "union"}


def test_the_catalog_loads_from_docs() -> None:
    assert REFERRALS_FILE.parts[-3:] == ("docs", "catalog", "referrals.yaml")
    assert CATALOG.referrals


def test_the_organisations_the_task_names_are_in_the_catalog() -> None:
    assert CATALOG.codes() >= NAMED_IN_THE_TASK


def test_the_referral_in_the_api_example_is_a_catalog_code() -> None:
    lines = (EXAMPLES_DIR / "chat-referral.sse").read_text(encoding="utf-8").splitlines()
    parts = [json.loads(line.removeprefix("data: ")) for line in lines if line[6:7] == "{"]
    (answer,) = [p for p in parts if p["type"] == "data-answer"]
    assert answer["data"]["referral"]["code"] in CATALOG.codes()


def test_the_scope_check_prompt_lists_the_catalog_as_signed_off() -> None:
    """`chat_route` holds each entry's `when` and `not_when` word for word (task 7.13): committed
    prompt text may go to the model as it is, and a changed catalog needs a new prompt version."""
    system = " ".join(route_prompt().system.split())
    listed = set(re.findall(r"- ([a-z_]+): ", system))
    assert listed == CATALOG.codes()
    for referral in CATALOG.referrals:
        assert f"- {referral.code}: {' '.join(referral.when.split())}" in system, referral.code
        assert f"Stays in scope: {' '.join(referral.not_when.split())}" in system, referral.code


def test_a_referral_is_found_by_code() -> None:
    assert CATALOG.get("legal_aid").code == "legal_aid"
    with pytest.raises(KeyError):
        CATALOG.get("TEST_unknown")


# --- The loader ----------------------------------------------------------------------------------

VALID = """\
version: "TEST"
referrals:
  - code: legal_aid
    organisation: {fi: TEST toimisto, sv: TEST byrå, en: TEST office}
    when: TEST when
    not_when: TEST not when
    text: TEST text
"""


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "referrals.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_loader_reads_a_valid_file(tmp_path: Path) -> None:
    loaded = load_referrals(write(tmp_path, VALID))
    assert loaded.codes() == {"legal_aid"}
    assert loaded.get("legal_aid").organisation[Locale.SV] == "TEST byrå"


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (("code: legal_aid", "code: Legal-Aid"), "code"),
        ((", en: TEST office", ""), "every locale"),
        (("en: TEST office", "en: TEST office, de: TEST"), "organisation"),
        (("    not_when: TEST not when\n", ""), "not_when"),
        (("text: TEST text", 'text: " "'), "text"),
        (("text: TEST text", "text: TEST text\n    url: TEST"), "url"),
    ],
    ids=["bad-code", "missing-locale", "unknown-locale", "no-not-when", "blank-text", "extra"],
)
def test_loader_refuses_malformed_files(
    tmp_path: Path, change: tuple[str, str], problem: str
) -> None:
    with pytest.raises(ReferralsError, match=problem):
        load_referrals(write(tmp_path, VALID.replace(*change)))


def test_loader_refuses_a_repeated_code(tmp_path: Path) -> None:
    repeated = VALID + VALID.split("referrals:\n", 1)[1]
    with pytest.raises(ReferralsError, match="unique"):
        load_referrals(write(tmp_path, repeated))


def test_loader_reports_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ReferralsError, match="cannot read"):
        load_referrals(tmp_path / "missing.yaml")
