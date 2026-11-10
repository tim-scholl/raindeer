"""The reference tables of `engines/rules` (task 6.2, D16 and D19): municipalities, housing
allowance municipality groups (938/2014 § 10), heating regions (§ 9 2 mom) and the
toimeentulotuki housing norms (decree 144/2024's annex), generated from the committed sources in
`evals/fixtures/reference/` and the Finlex corpus fixtures. File and data tests only."""

import ast
import gzip
import re
from datetime import date
from functools import cache
from itertools import pairwise
from pathlib import Path

import pytest

import raindeer.engines.rules.reference as reference
from raindeer.corpus.akn import parse_statute
from raindeer.corpus.history import HistoricalWording, build_history
from raindeer.domain.corpus import Language
from raindeer.engines.rules.reference import (
    HEATING_REGIONS,
    HOUSING_ALLOWANCE_GROUPS,
    HOUSING_NORMS,
    MUNICIPALITIES,
    TABLE_VERSION,
    HeatingRegion,
    HousingAllowanceGroup,
    HousingNorm,
)
from raindeer.evals.corpus_fixtures import fixture_path, read_manifest
from raindeer.evals.documents.paths import REPO_DIR
from raindeer.evals.rules_tables import TABLES_DIR, render_tables

REFERENCE_DIR = REPO_DIR / "evals" / "fixtures" / "reference"
KELA_LIMITS = REFERENCE_DIR / "kela" / "asumismenojen-ylarajat.txt"
CHECKED_ON = date(2026, 11, 10)
MODULES = (
    "municipalities",
    "housing_allowance_groups",
    "heating_regions",
    "toimeentulotuki_housing_norms",
)

TAMPERE = "837"
HELSINKI = "091"
AKAA = "020"


def _by_name(name: str) -> str:
    (code,) = (c for c, m in MUNICIPALITIES.items() if m.name_fi == name)
    return code


def _mainland() -> set[str]:
    return {code for code, municipality in MUNICIPALITIES.items() if not municipality.aland}


def test_all_municipalities_are_listed_and_aland_is_marked() -> None:
    assert len(MUNICIPALITIES) == 308
    aland = {code for code, m in MUNICIPALITIES.items() if m.aland}
    assert len(aland) == 16
    assert {MUNICIPALITIES[code].region_fi for code in aland} == {"Ahvenanmaa"}
    assert all(m.region_fi != "Ahvenanmaa" for c, m in MUNICIPALITIES.items() if c not in aland)
    assert all(re.fullmatch(r"\d{3}", code) for code in MUNICIPALITIES)


def test_every_mainland_municipality_has_a_group_a_region_and_a_norm_for_both_years() -> None:
    mainland = _mainland()
    assert len(mainland) == 292
    assert set(HOUSING_ALLOWANCE_GROUPS) == mainland
    assert set(HEATING_REGIONS) == mainland
    assert set(HOUSING_NORMS) == {2026, 2027}
    for norms in HOUSING_NORMS.values():
        assert set(norms) == mainland


def test_aland_municipalities_have_no_group_region_or_norm() -> None:
    aland = {code for code, m in MUNICIPALITIES.items() if m.aland}
    assert aland.isdisjoint(HOUSING_ALLOWANCE_GROUPS)
    assert aland.isdisjoint(HEATING_REGIONS)
    for norms in HOUSING_NORMS.values():
        assert aland.isdisjoint(norms)


def _group_names(group: HousingAllowanceGroup) -> set[str]:
    return {MUNICIPALITIES[c].name_fi for c, g in HOUSING_ALLOWANCE_GROUPS.items() if g is group}


def _split_names(text: str) -> set[str]:
    return {name for name in re.split(r",\s*|\s+ja\s+", text.rstrip(";.")) if name}


@cache
def _section_on_checked_day(key: str) -> HistoricalWording:
    versions = read_manifest()["statutes"]["938/2014"][Language.FIN]["versions"]
    parsed = [
        parse_statute(
            gzip.decompress(fixture_path("938/2014", Language.FIN, v["version"]).read_bytes())
        )
        for v in versions
    ]
    wording = build_history(parsed).in_force(key, CHECKED_ON)
    assert isinstance(wording, HistoricalWording)
    return wording


def test_the_heating_provinces_are_the_ones_938_2014_section_9_names() -> None:
    (_, second, *_) = _section_on_checked_day("9").subsections
    (east, north) = re.search(
        r"korotetaan \d+ prosenttia (.+?) maakunnissa ja \d+ prosenttia (.+?) maakunnissa",
        second,
    ).groups()  # type: ignore[union-attr]
    assert _split_names(east) == {"Etelä-Savon", "Pohjois-Savon", "Pohjois-Karjalan"}
    assert _split_names(north) == {"Pohjois-Pohjanmaan", "Kainuun", "Lapin"}

    # The table's provinces, in the nominative, are those six.
    def provinces(region: HeatingRegion) -> set[str]:
        return {MUNICIPALITIES[c].region_fi for c, r in HEATING_REGIONS.items() if r is region}

    assert provinces(HeatingRegion.EAST) == {"Etelä-Savo", "Pohjois-Savo", "Pohjois-Karjala"}
    assert provinces(HeatingRegion.NORTH) == {"Pohjois-Pohjanmaa", "Kainuu", "Lappi"}


def test_groups_one_and_two_equal_the_statutes_list_in_force_on_the_checked_day() -> None:
    wording = _section_on_checked_day("10")
    (listing,) = (s for s in wording.subsections if "I kuntaryhmään kuuluvat" in s)
    first = re.search(r"1\) I kuntaryhmään kuuluvat: (.+?);\n", listing)
    second = re.search(r"2\) II kuntaryhmään kuuluvat: (.+?);\n", listing)
    assert first is not None
    assert second is not None
    assert _group_names(HousingAllowanceGroup.GROUP_1) == _split_names(first.group(1))
    assert _group_names(HousingAllowanceGroup.GROUP_2) == _split_names(second.group(1))
    assert "3) III kuntaryhmään kuuluvat muut kuin 1 tai 2 kohdassa mainitut kunnat." in listing
    assert len(_group_names(HousingAllowanceGroup.GROUP_1)) == 4
    assert len(_group_names(HousingAllowanceGroup.GROUP_2)) == 24


def test_groups_one_and_two_equal_the_group_headings_of_kelas_page() -> None:
    lines = KELA_LIMITS.read_text(encoding="utf-8").splitlines()
    headings = [line for line, following in pairwise(lines) if following[:1] == "1"]
    assert headings[2] == "Muut kunnat"
    assert _group_names(HousingAllowanceGroup.GROUP_1) == _split_names(headings[0])
    assert _group_names(HousingAllowanceGroup.GROUP_2) == _split_names(headings[1])


def test_the_remaining_municipalities_are_group_three() -> None:
    assert len(_group_names(HousingAllowanceGroup.GROUP_3)) == 292 - 4 - 24


def test_spot_values_for_tampere_helsinki_and_akaa() -> None:
    assert MUNICIPALITIES[TAMPERE].name_fi == "Tampere"
    assert MUNICIPALITIES[TAMPERE].region_fi == "Pirkanmaa"
    assert MUNICIPALITIES[HELSINKI].name_fi == "Helsinki"
    assert MUNICIPALITIES[AKAA].name_fi == "Akaa"
    assert HOUSING_ALLOWANCE_GROUPS[TAMPERE] is HousingAllowanceGroup.GROUP_2
    assert HOUSING_ALLOWANCE_GROUPS[HELSINKI] is HousingAllowanceGroup.GROUP_1
    assert HOUSING_ALLOWANCE_GROUPS[AKAA] is HousingAllowanceGroup.GROUP_3
    assert HEATING_REGIONS[TAMPERE] is HeatingRegion.STANDARD
    assert HOUSING_NORMS[2026][TAMPERE] == HousingNorm(
        one_person=589, two_persons=743, three_persons=853, four_persons=925, per_further_person=107
    )
    assert HOUSING_NORMS[2027][TAMPERE] == HousingNorm(
        one_person=589, two_persons=765, three_persons=853, four_persons=971, per_further_person=107
    )
    assert HOUSING_NORMS[2026][AKAA].one_person == 522
    assert HOUSING_NORMS[2027][AKAA].one_person == 507


def test_heating_regions_follow_the_statutes_provinces() -> None:
    expected = {
        "Etelä-Savo": HeatingRegion.EAST,
        "Pohjois-Savo": HeatingRegion.EAST,
        "Pohjois-Karjala": HeatingRegion.EAST,
        "Pohjois-Pohjanmaa": HeatingRegion.NORTH,
        "Kainuu": HeatingRegion.NORTH,
        "Lappi": HeatingRegion.NORTH,
    }
    for code, region in HEATING_REGIONS.items():
        assert region is expected.get(MUNICIPALITIES[code].region_fi, HeatingRegion.STANDARD)
    assert {r for r in HEATING_REGIONS.values()} == set(HeatingRegion)


@pytest.mark.parametrize(
    ("name", "region"),
    [
        ("Rovaniemi", HeatingRegion.NORTH),
        ("Enontekiö", HeatingRegion.NORTH),
        ("Oulu", HeatingRegion.NORTH),
        ("Kajaani", HeatingRegion.NORTH),
        ("Kuopio", HeatingRegion.EAST),
        ("Joensuu", HeatingRegion.EAST),
        ("Mikkeli", HeatingRegion.EAST),
        ("Jyväskylä", HeatingRegion.STANDARD),
        ("Helsinki", HeatingRegion.STANDARD),
    ],
)
def test_heating_region_spot_values(name: str, region: HeatingRegion) -> None:
    assert HEATING_REGIONS[_by_name(name)] is region


def test_a_lapland_municipality_is_north() -> None:
    lapland = [c for c, m in MUNICIPALITIES.items() if m.region_fi == "Lappi"]
    assert lapland
    assert all(HEATING_REGIONS[c] is HeatingRegion.NORTH for c in lapland)


def test_norms_are_whole_euros_and_each_year_has_every_value() -> None:
    for norms in HOUSING_NORMS.values():
        for norm in norms.values():
            values = (
                norm.one_person,
                norm.two_persons,
                norm.three_persons,
                norm.four_persons,
                norm.per_further_person,
            )
            assert all(isinstance(v, int) and v > 0 for v in values)
            assert norm.one_person < norm.two_persons <= norm.three_persons <= norm.four_persons


def test_every_table_module_carries_the_table_version_and_its_source() -> None:
    assert TABLE_VERSION == "2026-11-10"
    for name in MODULES:
        module = __import__(f"raindeer.engines.rules.reference.{name}", fromlist=["x"])
        assert module.TABLE_VERSION == "2026-11-10"
        assert module.__doc__ is not None
        assert "Source" in module.__doc__
        assert "TEST" not in module.__doc__


def test_the_decree_tables_name_their_versions() -> None:
    doc = __import__(
        "raindeer.engines.rules.reference.toimeentulotuki_housing_norms", fromlist=["x"]
    ).__doc__
    assert doc is not None
    assert "fin@20250965" in doc
    assert "fin@20260765" in doc
    assert "144/2024" in doc


def test_regenerating_the_tables_changes_nothing() -> None:
    rendered = render_tables()
    assert {Path(name).stem for name in rendered} == set(MODULES)
    for name, text in rendered.items():
        assert (TABLES_DIR / name).read_bytes() == text.encode("utf-8"), name
    assert render_tables() == rendered


def test_the_generated_modules_are_found_by_the_engine_purity_test() -> None:
    # tests/engines/test_engines_pure.py parametrizes over `ENGINES_DIR.rglob("*.py")`.
    import raindeer.engines

    engines_dir = Path(raindeer.engines.__file__).parent
    found = {p.name for p in engines_dir.rglob("*.py")}
    assert {f"{name}.py" for name in MODULES} <= found
    assert Path(reference.__file__).parent == engines_dir / "rules" / "reference"


def test_the_generated_modules_import_only_pure_modules() -> None:
    allowed = {"__future__", "collections", "dataclasses", "enum", "typing"}
    for name in (*MODULES, "model", "__init__"):
        tree = ast.parse((TABLES_DIR / f"{name}.py").read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert {a.name.split(".")[0] for a in node.names} <= allowed, name
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                module = node.module or ""
                assert (
                    module.split(".")[0] in allowed
                    or module == "raindeer.engines.rules.reference"
                    or module.startswith("raindeer.engines.rules.reference.")
                ), name
