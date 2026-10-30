"""The static statute registry: the seven acts of phase 5 (task 5.1, ADR-0020)."""

import pytest

from raindeer.corpus.statutes import STATUTES, get_statute
from raindeer.domain.corpus import BenefitTag, Language, StatuteType, parse_statute_id

# Titles as Finlex's `docTitle` gives them in the `latest` consolidated versions (read 2026-10-26).
EXPECTED_TITLES = {
    "434/2003": ("Hallintolaki", "Förvaltningslag"),
    "938/2014": ("Laki yleisestä asumistuesta", "Lag om allmänt bostadsbidrag"),
    "1412/1997": ("Laki toimeentulotuesta", "Lag om utkomststöd"),
    "48/2026": ("Yleistukilaki", "Lag om allmänt stöd"),
    "150/1930": ("Laki säädettyjen määräaikain laskemisesta", "Lag om beräknande av laga tid"),
    "13/2003": (
        "Laki sähköisestä asioinnista viranomaistoiminnassa",
        "Lag om elektronisk kommunikation i myndigheternas verksamhet",
    ),
    "731/2001": ("Laki Kansaneläkelaitoksesta", "Lag om Folkpensionsanstalten"),
}

EXPECTED_TAGS = {
    "434/2003": {BenefitTag.PROCEDURE},
    "938/2014": {BenefitTag.HOUSING_ALLOWANCE},
    "1412/1997": {BenefitTag.TOIMEENTULOTUKI},
    "48/2026": {BenefitTag.YLEISTUKI},
    "150/1930": {BenefitTag.PROCEDURE},
    "13/2003": {BenefitTag.PROCEDURE},
    "731/2001": {BenefitTag.PROCEDURE},
}


def test_the_registry_holds_the_seven_acts() -> None:
    assert set(STATUTES) == set(EXPECTED_TITLES)


@pytest.mark.parametrize("statute_id", sorted(EXPECTED_TITLES))
def test_each_act_has_a_canonical_id_both_titles_and_its_tags(statute_id: str) -> None:
    statute = get_statute(statute_id)

    assert parse_statute_id(statute.statute_id) == statute.statute_id == statute_id
    assert statute.type is StatuteType.ACT
    assert (statute.titles[Language.FIN], statute.titles[Language.SWE]) == (
        EXPECTED_TITLES[statute_id]
    )
    assert statute.benefit_tags == EXPECTED_TAGS[statute_id]


def test_every_benefit_has_an_act() -> None:
    tagged = {tag for statute in STATUTES.values() for tag in statute.benefit_tags}
    assert tagged == set(BenefitTag)


def test_an_unknown_statute_is_refused() -> None:
    with pytest.raises(KeyError, match="1/2000"):
        get_statute("1/2000")


def test_a_statute_needs_both_titles() -> None:
    statute = get_statute("938/2014")
    with pytest.raises(ValueError, match="title"):
        statute.evolve(titles={Language.FIN: "Laki yleisestä asumistuesta"})
