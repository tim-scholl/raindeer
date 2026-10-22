"""The sourced rules table (ADR-0018, task 4.3): delivery rules per authority and method, appeal
windows per authority, benefit and appeal type, and reply periods per draft type (task 4.11),
each citing the statute sections it follows."""

import re
from datetime import date

import pytest

from raindeer.domain.kinds import AppealType, Authority, BenefitCode, DeliveryMethod
from raindeer.engines.deadlines.rules import (
    APPEAL_WINDOWS,
    DELIVERY_RULES,
    LETTER_PERIOD_RULE_ID,
    REPLY_RULES,
    TABLE_VERSION,
    AppealWindow,
    DeliveryRule,
    ReplyRule,
    appeal_window,
    delivery_rule,
    earliest_delivery_rule,
)
from raindeer.engines.deadlines.sources import LegalSource

RULES: tuple[DeliveryRule | AppealWindow | ReplyRule, ...] = (
    *DELIVERY_RULES,
    *APPEAL_WINDOWS,
    *REPLY_RULES,
)
# The EU regulations the table cites, by number, with their CELEX numbers on EUR-Lex.
EU_CELEX = {"2016/679": "32016R0679", "1182/71": "31971R1182"}
ALL_AUTHORITIES: tuple[Authority | None, ...] = (*Authority, None)


def test_rule_ids_are_unique_and_dotted() -> None:
    ids = [rule.id for rule in RULES] + [LETTER_PERIOD_RULE_ID]
    assert len(ids) == len(set(ids))
    for rule_id in ids:
        assert re.fullmatch(r"[a-z_]+(\.[a-z_]+)+", rule_id), rule_id


def test_table_version_is_a_date_no_source_is_checked_after() -> None:
    version = date.fromisoformat(TABLE_VERSION)
    for rule in RULES:
        assert rule.sources, rule.id
        for source in rule.sources:
            assert source.checked_on <= version, rule.id


def _sources() -> list[LegalSource]:
    return list({s.model_dump_json(): s for rule in RULES for s in rule.sources}.values())


@pytest.mark.parametrize("source", _sources(), ids=lambda s: f"{s.statute_id} {s.section}")
def test_each_source_points_at_its_text_on_finlex_or_eur_lex(source: LegalSource) -> None:
    if source.statute_id in EU_CELEX:
        url = f"https://eur-lex.europa.eu/legal-content/FI/TXT/?uri=CELEX:{EU_CELEX[source.statute_id]}"
        section = r"\d+ artikla( \d+ kohta( [a-z] alakohta)?)?"
    else:
        number, year = source.statute_id.split("/")
        url = f"https://www.finlex.fi/fi/laki/ajantasa/{year}/{year}{int(number):04d}"
        section = r"\d+( [a-z])? §"
    assert source.url == url
    assert re.fullmatch(section, source.section), source.section
    assert source.statute and source.text.endswith(".")


# The deemed day of service, in days after sending: Kela's act for its own benefits (731/2001
# § 20 a: post and electronic on the 7th day), otherwise the Administrative Procedure Act (434/2003
# § 59 post on the 7th day, § 60 handed over on the day itself) and the act on electronic services
# (13/2003 § 19: the 3rd day).
EXPECTED_DELIVERY = {
    (Authority.KELA, DeliveryMethod.POST): ("delivery.kela.post", 7),
    (Authority.KELA, DeliveryMethod.ELECTRONIC): ("delivery.kela.electronic", 7),
    (Authority.KELA, DeliveryMethod.IN_PERSON): ("delivery.in_person", 0),
    (Authority.EMPLOYMENT_SERVICES, DeliveryMethod.POST): ("delivery.post", 7),
    (Authority.EMPLOYMENT_SERVICES, DeliveryMethod.ELECTRONIC): ("delivery.electronic", 3),
    (Authority.EMPLOYMENT_SERVICES, DeliveryMethod.IN_PERSON): ("delivery.in_person", 0),
    (Authority.OTHER, DeliveryMethod.POST): ("delivery.post", 7),
    (Authority.OTHER, DeliveryMethod.ELECTRONIC): ("delivery.electronic", 3),
    (Authority.OTHER, DeliveryMethod.IN_PERSON): ("delivery.in_person", 0),
    (None, DeliveryMethod.POST): ("delivery.post", 7),
    (None, DeliveryMethod.ELECTRONIC): ("delivery.electronic", 3),
    (None, DeliveryMethod.IN_PERSON): ("delivery.in_person", 0),
}


@pytest.mark.parametrize(("key", "expected"), EXPECTED_DELIVERY.items(), ids=str)
def test_delivery_rule_per_authority_and_method(
    key: tuple[Authority | None, DeliveryMethod], expected: tuple[str, int]
) -> None:
    rule = delivery_rule(*key)
    assert (rule.id, rule.days_after_sending) == expected
    assert rule.method is key[1]


def test_every_delivery_rule_is_reachable_and_each_key_appears_once() -> None:
    keys = [(rule.authority, rule.method) for rule in DELIVERY_RULES]
    assert len(keys) == len(set(keys))
    assert {rule.authority for rule in DELIVERY_RULES} == {Authority.KELA, None}
    # The general rules cover every method, so any authority gets one.
    assert {rule.method for rule in DELIVERY_RULES if rule.authority is None} == set(DeliveryMethod)


@pytest.mark.parametrize("authority", ALL_AUTHORITIES, ids=str)
def test_the_earliest_delivery_is_in_person(authority: Authority | None) -> None:
    # Owner, 2026-10-16 (task 4.3): handing over stays a candidate for Kela too.
    earliest = earliest_delivery_rule(authority)
    assert earliest.id == "delivery.in_person"
    assert all(
        earliest.days_after_sending <= delivery_rule(authority, m).days_after_sending
        for m in DeliveryMethod
    )


# The acts give a valitus for housing allowance (938/2014 §§ 34-35) and yleistuki (48/2026
# §§ 35-36) and a reconsideration for toimeentulotuki (1412/1997 § 24, 434/2003 § 49 c); 30
# days from service each.
EXPECTED_WINDOWS = {
    (Authority.KELA, BenefitCode.HOUSING_ALLOWANCE, AppealType.APPEAL): (
        "appeal.kela.housing_allowance.appeal",
        30,
    ),
    (Authority.KELA, BenefitCode.YLEISTUKI, AppealType.APPEAL): (
        "appeal.kela.yleistuki.appeal",
        30,
    ),
    (Authority.KELA, BenefitCode.TOIMEENTULOTUKI, AppealType.RECONSIDERATION): (
        "appeal.kela.toimeentulotuki.reconsideration",
        30,
    ),
}


def test_the_appeal_windows_are_exactly_the_sourced_rows() -> None:
    table = {(w.authority, w.benefit, w.appeal_type): (w.id, w.days) for w in APPEAL_WINDOWS}
    assert table == EXPECTED_WINDOWS


@pytest.mark.parametrize("authority", ALL_AUTHORITIES, ids=str)
@pytest.mark.parametrize("benefit", [*BenefitCode, None], ids=str)
@pytest.mark.parametrize("appeal_type", AppealType, ids=str)
def test_appeal_window_lookup(
    authority: Authority | None, benefit: BenefitCode | None, appeal_type: AppealType
) -> None:
    window = appeal_window(authority, benefit, appeal_type)
    expected = EXPECTED_WINDOWS.get((authority, benefit, appeal_type))
    assert (None if window is None else (window.id, window.days)) == expected


def test_a_housing_allowance_reconsideration_has_no_row() -> None:
    # Owner, 2026-10-16 (task 4.3): the table follows the act, not the synthetic letters.
    assert (
        appeal_window(Authority.KELA, BenefitCode.HOUSING_ALLOWANCE, AppealType.RECONSIDERATION)
        is None
    )
