"""The parameter seed without a database (task 6.1; ADR-0021 and its amendment 2026-11-10):
`corpus/parameters.yaml` is D12's table, quotes are checked against the committed reference
snapshots (and a max-cost line under its group's heading), and a value must be in its quote, read
in Finnish number formats. The corpus sources and the writes are in
test_corpus_parameters_seed.py."""

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from raindeer.commands.corpus.seed_parameters import (
    PARAMETERS_FILE,
    REFERENCE_DIR,
    ParameterSeed,
    external_problems,
    load_seed,
    numbers_in,
    read_snapshot,
)
from raindeer.domain.corpus import (
    CorpusParameterSource,
    ExternalParameterSource,
    Parameter,
    ParameterNotReviewedError,
    ParameterSourceKind,
    ParameterUnit,
)
from raindeer.domain.ids import new_id

NOW_ISO = "2026-11-10T09:00:00+00:00"
REVIEWED_ON = date(2026, 11, 10)
# The study aid's rows (phase 12, D8): reviewed and read on the day of phase 12's planning.
STUDY_AID_REVIEWED_ON = date(2026, 11, 21)
OPEN = None
Y2026 = (date(2026, 1, 1), date(2027, 1, 1))
Y2025_2026 = (date(2025, 1, 1), date(2027, 1, 1))
YLEISTUKI_OPEN = (date(2026, 5, 1), OPEN)


def _same(
    names: list[str], values: list[str], unit: str, valid: tuple[date, date | None]
) -> dict[tuple[str, date], tuple[Decimal, str, date | None]]:
    return {(n, valid[0]): (Decimal(v), unit, valid[1]) for n, v in zip(names, values, strict=True)}


def _group(
    number: int, values: list[str]
) -> dict[tuple[str, date], tuple[Decimal, str, date | None]]:
    prefix = f"housing_allowance.max_costs.group_{number}"
    names = [*(f"{prefix}.persons_{n}" for n in range(1, 5)), f"{prefix}.additional_person"]
    return _same(names, values, "eur", Y2026)


# D12, row by row: (name, valid_from) → (value, unit, valid_to).
D12: dict[tuple[str, date], tuple[Decimal, str, date | None]] = {
    **_same(
        ["housing_allowance.support_rate", "housing_allowance.deductible_rate"],
        ["70", "50"],
        "percent",
        (date(2026, 1, 1), OPEN),
    ),
    **_same(
        ["housing_allowance.deductible_minimum", "housing_allowance.minimum_payable"],
        ["10", "15"],
        "eur",
        (date(2026, 1, 1), OPEN),
    ),
    **_same(
        [
            "housing_allowance.full_support_income_base",
            "housing_allowance.full_support_income_per_adult",
            "housing_allowance.full_support_income_per_child",
            "housing_allowance.water_per_person",
            "housing_allowance.heating_first_person",
            "housing_allowance.heating_additional_person",
            "housing_allowance.heating_first_person_east",
            "housing_allowance.heating_additional_person_east",
            "housing_allowance.heating_first_person_north",
            "housing_allowance.heating_additional_person_north",
        ],
        ["667", "94", "296", "20", "46", "16", "48", "17", "50", "17"],
        "eur",
        Y2026,
    ),
    **_group(1, ["563", "808", "1019", "1188", "148"]),
    **_group(2, ["447", "652", "828", "981", "134"]),
    **_group(3, ["394", "574", "734", "875", "129"]),
    ("yleistuki.full_daily", date(2026, 5, 1)): (Decimal("37.21"), "eur", date(2027, 1, 1)),
    **_same(["yleistuki.days_per_month"], ["21.5"], "days", YLEISTUKI_OPEN),
    **_same(
        ["yleistuki.earned_income_rate", "yleistuki.means_test_rate"],
        ["50", "50"],
        "percent",
        YLEISTUKI_OPEN,
    ),
    **_same(["yleistuki.means_test_limit"], ["311"], "eur", YLEISTUKI_OPEN),
    ("toimeentulotuki.basic_amount_single", date(2026, 1, 1)): (
        Decimal("596.32"),
        "eur",
        date(2026, 3, 1),
    ),
    ("toimeentulotuki.basic_amount_single", date(2026, 3, 1)): (
        Decimal("578.43"),
        "eur",
        date(2027, 1, 1),
    ),
    **_same(
        [
            "toimeentulotuki.other_adult_share",
            "toimeentulotuki.single_parent_increase",
            "toimeentulotuki.child_10_17_share",
            "toimeentulotuki.child_under_10_share",
        ],
        ["86", "15", "72.2", "65"],
        "percent",
        (date(2026, 3, 1), OPEN),
    ),
    **_same(
        ["toimeentulotuki.second_child_reduction", "toimeentulotuki.third_child_reduction"],
        ["5", "10"],
        "percent",
        (date(2026, 3, 1), OPEN),
    ),
    # Phase 12, D8: Kela's 2025-2026 figures of the study grant's income limit.
    **_same(
        [
            "study_aid.aid_month_limit",
            "study_aid.other_month_limit",
            "study_aid.limit_tolerance",
        ],
        ["1118", "3355", "374"],
        "eur",
        Y2025_2026,
    ),
    **_same(["study_aid.recovery_surcharge"], ["7.5"], "percent", Y2025_2026),
}

# Which rows cite the corpus, by statute and section key; every other row is external.
CORPUS_SOURCES = {
    "housing_allowance.support_rate": ("938/2014", "8"),
    "housing_allowance.deductible_rate": ("938/2014", "16"),
    "housing_allowance.deductible_minimum": ("938/2014", "16"),
    "housing_allowance.minimum_payable": ("938/2014", "24"),
    "yleistuki.means_test_limit": ("48/2026", "17"),
    "yleistuki.means_test_rate": ("48/2026", "17"),
    "toimeentulotuki.other_adult_share": ("1412/1997", "9"),
    "toimeentulotuki.single_parent_increase": ("1412/1997", "9"),
    "toimeentulotuki.child_10_17_share": ("1412/1997", "9"),
    "toimeentulotuki.child_under_10_share": ("1412/1997", "9"),
}
SNAPSHOTS = {
    "housing_allowance": "kela/asumismenojen-ylarajat.txt",
    "yleistuki.full_daily": "kela/yleistuki.txt",
    "yleistuki.days_per_month": "finlex/2002-1290/fin@20260629.xml.gz",
    "yleistuki.earned_income_rate": "finlex/2002-1290/fin@20260629.xml.gz",
    "toimeentulotuki": "kela/toimeentulotuki-ohje.txt",
    "study_aid": "kela/opintotuki-tulot-korkeakoulu.txt",
}
GROUP_HEADINGS = {
    1: "Espoo, Helsinki, Kauniainen ja Vantaa",
    2: "Hyvinkää, Hämeenlinna, Joensuu, Jyväskylä, Järvenpää, Kerava, Kirkkonummi, Kuopio, Lahti,"
    " Lohja, Nokia, Nurmijärvi, Oulu, Porvoo, Raisio, Riihimäki, Rovaniemi, Seinäjoki, Sipoo,"
    " Siuntio, Tampere, Turku, Tuusula ja Vihti",
    3: "Muut kunnat",
}


def _reviewed_on(name: str) -> date:
    return STUDY_AID_REVIEWED_ON if name.startswith("study_aid.") else REVIEWED_ON


def test_the_seed_file_is_d12_reviewed_by_the_owner() -> None:
    seed = load_seed()

    rows = {
        (entry.name, entry.valid_from): (entry.value, entry.unit.value, entry.valid_to)
        for entry in seed.parameters
    }
    assert len(rows) == len(seed.parameters) == 46
    assert rows == D12
    for entry in seed.parameters:
        assert (entry.reviewed_by, entry.reviewed_on) == ("owner", _reviewed_on(entry.name))


def test_each_row_cites_d12s_source() -> None:
    for entry in load_seed().parameters:
        source = entry.source
        if entry.name in CORPUS_SOURCES:
            assert source.kind is ParameterSourceKind.CORPUS, entry.name
            assert (source.statute, source.section) == CORPUS_SOURCES[entry.name], entry.name
            continue
        assert source.kind is ParameterSourceKind.EXTERNAL, entry.name
        snapshot = SNAPSHOTS.get(entry.name) or SNAPSHOTS[entry.name.split(".")[0]]
        assert source.snapshot == snapshot, entry.name
        assert source.read_on == _reviewed_on(entry.name), entry.name
        if ".max_costs.group_" in entry.name:
            group = int(entry.name.split(".group_")[1].split(".")[0])
            assert source.under == GROUP_HEADINGS[group], entry.name
        else:
            assert source.under is None, entry.name


def test_every_external_quote_is_in_its_snapshot() -> None:
    assert external_problems(load_seed(), REFERENCE_DIR) == []


@pytest.mark.parametrize(
    ("quote", "numbers"),
    [
        (
            "Perusomavastuu = 0,5 x [T – (667 + 94 x A + 296 x L)]",  # noqa: RUF001 - Kela's dash
            {"0.5", "667", "94", "296"},
        ),
        (
            "yli 4 henkilöä, asumismenoiksi hyväksytään enintään 1 188 e/kk + 148 e/kk",
            {"4", "1188", "148"},
        ),
        ("katsotaan kuukauteen sisältyvän 21,5 työpäivää", {"21.5"}),
        ("10–17-vuotiaalla lapsella 72,2 prosenttia", {"10", "17", "72.2"}),  # noqa: RUF001
        ("toisesta lapsesta on 5 % ja kolmannesta 10 % alempi", {"5", "10"}),
        ("1.1. - 28.2.2026 596,32 euroa", {"1", "28", "2", "2026", "596.32"}),
        ("korotettu 15 %:lla", {"15"}),
        # Kela writes a no-break space between thousands.
        ("tulorajan (2\u00a0606 e) ylittävistä", {"2606"}),
    ],
)
def test_numbers_are_read_in_finnish_formats(quote: str, numbers: set[str]) -> None:
    assert numbers_in(quote) == {Decimal(n) for n in numbers}


def test_an_xml_snapshot_reads_as_its_sections_text() -> None:
    lines = read_snapshot(REFERENCE_DIR, "finlex/2002-1290/fin@20260629.xml.gz")
    assert any("katsotaan kuukauteen sisältyvän 21,5 työpäivää" in line for line in lines)


def test_a_text_snapshot_leaves_out_its_comment_header() -> None:
    lines = read_snapshot(REFERENCE_DIR, "kela/yleistuki.txt")
    assert lines[0] == "37,21 e/pv"
    assert not any(line.startswith("#") for line in lines)


KELA_PAGE: dict[str, Any] = {
    "kind": "external",
    "title": "Kela: Asumismenojen ylärajat",
    "url": "https://www.kela.fi/asumismenojen-ylarajat",
    "published": date(2026, 9, 26),
    "read_on": date(2026, 11, 10),
    "snapshot": "kela/asumismenojen-ylarajat.txt",
}


def entry(**changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "name": "test.water",
        "value": 20,
        "unit": "eur",
        "valid_from": date(2026, 1, 1),
        "valid_to": date(2027, 1, 1),
        "source": KELA_PAGE,
        "quote": "Vesimaksuksi hyväksytään 20 e/kk henkilöä kohti.",
        "reviewed_by": "owner",
        "reviewed_on": REVIEWED_ON,
    }
    return {**base, **changes}


def seed_of(*entries: dict[str, Any]) -> ParameterSeed:
    return ParameterSeed.model_validate({"parameters": list(entries)})


def grouped(group: int, quote: str, value: int) -> dict[str, Any]:
    return entry(
        name=f"test.group_{group}.persons_1",
        value=value,
        quote=quote,
        source={**KELA_PAGE, "under": GROUP_HEADINGS[group]},
    )


def test_a_seed_with_true_quotes_has_no_problems() -> None:
    seed = seed_of(
        entry(),
        grouped(1, "1 henkilö, asumismenoiksi hyväksytään enintään 563 e/kk", 563),
        grouped(3, "1 henkilö, asumismenoiksi hyväksytään enintään 394 e/kk", 394),
    )
    assert external_problems(seed, REFERENCE_DIR) == []


def test_a_line_of_a_later_group_is_refused_whatever_the_seed_names() -> None:
    # Only groups 1 and 2 are named: a group's lines end at its last "N henkilö" line, not at the
    # next heading the seed happens to name.
    seed = seed_of(
        grouped(1, "1 henkilö, asumismenoiksi hyväksytään enintään 447 e/kk", 447),
        grouped(2, "1 henkilö, asumismenoiksi hyväksytään enintään 394 e/kk", 394),
    )
    under = "kela/asumismenojen-ylarajat.txt under"
    assert external_problems(seed, REFERENCE_DIR) == [
        f"test.group_1.persons_1: the quote isn't in {under} {GROUP_HEADINGS[1]!r}",
        f"test.group_2.persons_1: the quote isn't in {under} {GROUP_HEADINGS[2]!r}",
    ]


@pytest.mark.parametrize(
    ("changed", "problem"),
    [
        (
            entry(quote="Vesimaksuksi hyväksytään 20 e/kk TEST henkilöä kohti."),
            "test.water: the quote isn't in kela/asumismenojen-ylarajat.txt",
        ),
        (
            entry(value=25),
            "test.water: the value 25 isn't in its quote",
        ),
        (
            entry(value=2),
            "test.water: the value 2 isn't in its quote",
        ),
        (
            grouped(2, "1 henkilö, asumismenoiksi hyväksytään enintään 563 e/kk", 563),
            "test.group_2.persons_1: the quote isn't in kela/asumismenojen-ylarajat.txt under"
            f" {GROUP_HEADINGS[2]!r}",
        ),
        (
            entry(source={**KELA_PAGE, "under": "TEST no such heading"}),
            "test.water: the heading 'TEST no such heading' is on 0 lines of"
            " kela/asumismenojen-ylarajat.txt, not one",
        ),
        (
            entry(source={**KELA_PAGE, "snapshot": "kela/TEST-missing.txt"}),
            "test.water: no snapshot kela/TEST-missing.txt",
        ),
        (
            # Only in the snapshot's `#` header.
            entry(quote="read 2026-11-10", value=2026),
            "test.water: the quote isn't in kela/asumismenojen-ylarajat.txt",
        ),
    ],
)
def test_an_external_entry_is_refused(changed: dict[str, Any], problem: str) -> None:
    assert external_problems(seed_of(changed), REFERENCE_DIR) == [problem]


def test_a_quote_may_span_lines_of_the_snapshot() -> None:
    guideline = {
        **KELA_PAGE,
        "title": "Kela: Toimeentulotuki (etuusohje)",
        "url": "https://www.kela.fi/etti/Toimeentulotuki.pdf",
        "published": date(2026, 10, 30),
        "snapshot": "kela/toimeentulotuki-ohje.txt",
    }
    seed = seed_of(
        entry(
            value=5,
            unit="percent",
            source=guideline,
            quote="perusosa toisesta lapsesta on 5 % ja kolmannesta",
        )
    )
    assert external_problems(seed, REFERENCE_DIR) == []


def test_a_snapshot_path_stays_under_the_reference_directory() -> None:
    with pytest.raises(ValidationError, match="snapshot"):
        seed_of(entry(source={**KELA_PAGE, "snapshot": "../kela/yleistuki.txt"}))
    with pytest.raises(ValidationError, match="snapshot"):
        seed_of(entry(source={**KELA_PAGE, "snapshot": "/etc/hosts"}))


def test_overlapping_periods_of_one_name_are_refused() -> None:
    with pytest.raises(ValidationError, match=r"test\.water: .* overlap"):
        seed_of(entry(), entry(valid_from=date(2026, 6, 1), valid_to=None))
    seed_of(entry(), entry(valid_from=date(2027, 1, 1), valid_to=None))


def test_a_euro_amount_has_at_most_cents() -> None:
    with pytest.raises(ValidationError, match="cents"):
        seed_of(entry(value=Decimal("20.001")))


def test_a_review_names_both_who_and_when() -> None:
    with pytest.raises(ValidationError, match="reviewed_by and reviewed_on"):
        seed_of(entry(reviewed_on=None))
    seed_of(entry(reviewed_by=None, reviewed_on=None))


def test_the_seed_file_lives_with_the_corpus_package() -> None:
    backend = Path(__file__).resolve().parents[2]
    assert backend / "src/raindeer/corpus/parameters.yaml" == PARAMETERS_FILE
    assert backend.parent / "evals/fixtures/reference" == REFERENCE_DIR


def parameter(**changes: Any) -> Parameter:
    base: dict[str, Any] = {
        "id": new_id(),
        "created_at": NOW_ISO,
        "updated_at": NOW_ISO,
        "name": "test.rate",
        "value": Decimal(70),
        "unit": ParameterUnit.PERCENT,
        "valid_from": date(2026, 1, 1),
        "valid_to": None,
        "source": {"kind": "corpus", "section_version_id": new_id()},
        "source_quote": "TEST 70 prosenttia",
        "reviewed_by": "owner",
        "reviewed_on": REVIEWED_ON,
        "notes": None,
    }
    return Parameter.model_validate({**base, **changes})


def test_a_served_parameter_carries_its_source_of_either_kind() -> None:
    corpus = parameter()
    assert isinstance(corpus.served().source, CorpusParameterSource)
    external = parameter(source=KELA_PAGE)
    served = external.served()
    assert isinstance(served.source, ExternalParameterSource)
    assert served.source.snapshot == "kela/asumismenojen-ylarajat.txt"
    assert served.source_quote == "TEST 70 prosenttia"


def test_an_unreviewed_parameter_is_not_served() -> None:
    with pytest.raises(ParameterNotReviewedError):
        parameter(reviewed_by=None, reviewed_on=None).served()


def test_an_external_source_is_read_after_it_was_published() -> None:
    with pytest.raises(ValidationError, match="published"):
        parameter(source={**KELA_PAGE, "read_on": date(2026, 9, 1)})
