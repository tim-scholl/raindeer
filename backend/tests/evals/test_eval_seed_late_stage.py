"""The late-stage persona files (task 9.8): a persona's case file after months of use, for the
demo's third stage, with review dates, what happened to each deadline, saved scenarios and
drafts beside the persona file's documents."""

from pathlib import Path

import pytest

from raindeer.domain.statuses import DraftStatus
from raindeer.evals.documents.golden import load_golden
from raindeer.evals.documents.paths import GOLDEN_DIR
from raindeer.evals.seed import LATE_STAGE, LATE_STAGE_DIR, PersonaError, load_late_stage

GOLDEN = load_golden(GOLDEN_DIR)


def test_the_late_stage_files_are_aleksis() -> None:
    assert LATE_STAGE == ("aleksi",)
    assert sorted(p.stem for p in LATE_STAGE_DIR.glob("*.yaml")) == ["aleksi"]


def test_aleksis_late_stage_holds_what_the_demo_shows() -> None:
    late = load_late_stage("aleksi")
    assert late.persona == "aleksi" and late.test is True
    assert "TEST" in (LATE_STAGE_DIR / "aleksi.yaml").read_text(encoding="utf-8")
    assert set(late.documents) == {d.id for d in GOLDEN.values() if d.persona == "aleksi"}
    # The demo's script is in English.
    assert late.locale.value == "en"
    assert any(d.done is not None for d in late.deadlines.values())
    assert len(late.scenarios) >= 2
    finals = {d.statuses[-1].status if d.statuses else DraftStatus.DRAFTING for d in late.drafts}
    assert {DraftStatus.SUBMITTED, DraftStatus.DRAFTING} <= finals
    # The income mismatch the story shows is answered here: a user of months has dealt with it.
    assert {(f.kind.value, f.accepted is not None) for f in late.findings} == {
        ("income_mismatch", True)
    }


def _write(directory: Path, body: str) -> None:
    (directory / "aleksi.yaml").write_text(body, encoding="utf-8")


_VALID = """\
test: true
persona: aleksi
locale: en
seeded_on: 2026-10-04
onboarding:
  - {key: household.adults, value: {type: integer, value: 1}}
documents: [aleksi-yleistuki, aleksi-payslip-2026-09, aleksi-housing-allowance-revised]
untracked_deadlines: []
reviewed:
  aleksi-payslip-2026-09: 2026-09-16
deadlines:
  aleksi-housing-allowance-revised: {tracked: 2026-09-18, done: 2026-09-30}
findings:
  - {kind: income_mismatch, accepted: 2026-09-18}
scenarios:
  - saved_on: 2026-09-26
    type: take_job
    inputs: {work_time: full_time}
drafts:
  - source: aleksi-housing-allowance-revised
    period_start: 2026-09-01
    created_on: 2026-09-20
    fields: {own_words: TEST}
    statuses:
      - {status: ready, day: 2026-09-30}
      - {status: submitted, day: 2026-09-30}
  - type: data_request
    created_on: 2026-10-03
    fields: {recipient: kela}
"""


def test_the_valid_late_sample_loads(tmp_path: Path) -> None:
    _write(tmp_path, _VALID)
    late = load_late_stage("aleksi", tmp_path)
    assert late.deadlines["aleksi-housing-allowance-revised"].done is not None
    assert late.drafts[0].statuses[-1].status is DraftStatus.SUBMITTED
    assert late.drafts[1].source is None
    assert late.findings[0].accepted is not None


@pytest.mark.parametrize(
    ("change", "message"),
    [
        # The persona file's own checks still hold.
        (("persona: aleksi", "persona: sanna"), "file name"),
        (("aleksi-payslip-2026-09: 2026-09-16", "aleksi-rental-agreement: 2026-09-16"), "reviewed"),
        (("aleksi-payslip-2026-09: 2026-09-16", "aleksi-payslip-2026-09: 2026-09-14"), "receipt"),
        (("{tracked: 2026-09-18, done", "{tracked: 2026-09-16, done"), "receipt"),
        (("done: 2026-09-30}", "done: 2026-09-17}"), "done"),
        (("{tracked: 2026-09-18, done: 2026-09-30}", "{done: 2026-09-30}"), "done"),
        (("done: 2026-09-30}", "done: 2026-09-30, dismissed: 2026-09-30}"), "dismissed"),
        (("{tracked: 2026-09-18, done: 2026-09-30}", "{}"), "deadline"),
        (("aleksi-housing-allowance-revised: {", "aleksi-payslip-2026-09: {"), "Kela letter"),
        (
            ("untracked_deadlines: []", "untracked_deadlines: [aleksi-housing-allowance-revised]"),
            "untracked",
        ),
        (("saved_on: 2026-09-26", "saved_on: 2026-10-05"), "seeded_on"),
        (("saved_on: 2026-09-26", "saved_on: 2026-05-01"), "first document"),
        (("accepted: 2026-09-18}", "accepted: 2026-09-18, dismissed: 2026-09-18}"), "accepted"),
        (("{kind: income_mismatch, accepted: 2026-09-18}", "{kind: income_mismatch}"), "accepted"),
        (("accepted: 2026-09-18}", "accepted: 2026-10-05}"), "seeded_on"),
        (
            ("  - type: data_request\n", "  - period_start: 2026-09-01\n    type: data_request\n"),
            "source",
        ),
        (("  - type: data_request\n", "  - type: null\n"), "source"),
        (
            ("  - source: aleksi-housing-allowance-revised", "  - source: aleksi-payslip-2026-09"),
            "Kela letter",
        ),
        (
            ("  - source: aleksi-housing-allowance-revised", "  - source: aleksi-nothing"),
            "documents",
        ),
        (("created_on: 2026-09-20", "created_on: 2026-09-16"), "receipt"),
        (("{status: ready, day: 2026-09-30}", "{status: ready, day: 2026-09-19}"), "order"),
        (("      - {status: ready, day: 2026-09-30}\n", ""), "drafting"),
        (
            ("{status: submitted, day: 2026-09-30}", "{status: discarded, day: 2026-09-30}"),
            "status",
        ),
    ],
)
def test_a_broken_late_stage_file_is_refused(
    tmp_path: Path, change: tuple[str, str], message: str
) -> None:
    old, new = change
    assert old in _VALID
    _write(tmp_path, _VALID.replace(old, new))
    with pytest.raises(PersonaError, match=message):
        load_late_stage("aleksi", tmp_path)
