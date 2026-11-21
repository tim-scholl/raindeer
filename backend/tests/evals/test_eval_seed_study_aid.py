"""The study grant months a persona records on top of the seeded file (phase 12 task 12.5, D13):
the demo's Iida file and the loader's refusals. The persona file itself is not touched (R2)."""

from datetime import date
from pathlib import Path

import pytest

from raindeer.evals.seed import STUDY_AID, STUDY_AID_DIR, PersonaError, load_study_aid


def test_the_study_aid_files_are_iidas() -> None:
    assert STUDY_AID == ("iida",)
    assert sorted(p.stem for p in STUDY_AID_DIR.glob("*.yaml")) == ["iida"]


def test_iidas_months_are_d13s() -> None:
    aid = load_study_aid("iida")
    assert aid.test is True and "TEST" in (STUDY_AID_DIR / "iida.yaml").read_text("utf-8")
    assert (aid.year, aid.amount.cents) == (2026, 57_538)
    assert [m.isoformat() for m in aid.months] == [
        f"2026-{month:02d}-01" for month in (1, 2, 3, 4, 9, 10, 11, 12)
    ]
    # The demo clock: October is the current month.
    assert aid.recorded_on == date(2026, 10, 5)


_VALID = """\
test: true
persona: iida
recorded_on: 2026-10-05
year: 2026
amount: {cents: 57538, currency: EUR}
months: [2026-09-01, 2026-10-01]
"""


def _load(directory: Path, body: str) -> None:
    (directory / "iida.yaml").write_text(body, encoding="utf-8")
    load_study_aid("iida", directory)


def test_a_valid_sample_loads(tmp_path: Path) -> None:
    _load(tmp_path, _VALID)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (("test: true\n", ""), "test"),
        (("persona: iida", "persona: jari"), "doesn't match the file name"),
        (("recorded_on: 2026-10-05", "recorded_on: 2026-09-28"), "before the persona's seeded_on"),
        (("2026-10-01]", "2026-10-02]"), "first day of a month"),
        (("2026-10-01]", "2026-09-01]"), "listed twice"),
        (("2026-10-01]", "2027-01-01]"), "in the year"),
        (("months: [2026-09-01, 2026-10-01]", "months: []"), "no months"),
        (("cents: 57538", "cents: 0"), "above zero"),
        (("year: 2026", "year: 2026\nextra: 1"), "extra"),
    ],
)
def test_a_broken_file_is_refused(tmp_path: Path, change: tuple[str, str], message: str) -> None:
    with pytest.raises(PersonaError, match=message):
        _load(tmp_path, _VALID.replace(*change))


def test_a_missing_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(PersonaError, match="cannot read"):
        load_study_aid("iida", tmp_path)
