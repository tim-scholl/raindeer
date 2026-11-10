"""The assessment on the five seeded personas (task 6.6), without a database: each persona's case
file is built in memory as the seed leaves it (task 7.2) — the onboarding answers, then every
golden document's facts and decision rows in arrival order, each confirmed fact superseding the
key's confirmed one (for its month, if periodic) — from the golden extractions as recorded. The
latest payslip gives the withholding rate (D11). TEST personas, synthetic data.

The synthetic Kela letters' amounts weren't derived from the law (up-front decision D3): their
reproduction differs, except Aleksi's yleistuki (37,21 EUR a day, the full amount).
"""

from datetime import date
from decimal import Decimal
from uuid import NAMESPACE_URL, UUID, uuid5

from case_support import AT, EVENT, USER, cents, ref
from rules_support import served_parameters

from raindeer.domain.extraction import EXTRACTION_MODELS, EXTRACTION_SCHEMA_VERSION
from raindeer.domain.extraction.kela_decision import KelaDecisionExtraction
from raindeer.domain.fact_keys import ProvenanceKind, fact_month
from raindeer.domain.ids import new_id
from raindeer.domain.kinds import BenefitCode, DocumentType, ParsePath
from raindeer.domain.models import Decision, Extraction, Fact
from raindeer.domain.statuses import (
    BenefitStatus,
    DecisionStatus,
    ExtractionStatus,
    FactStatus,
)
from raindeer.domain.values import FactValue, Money, MoneyValue
from raindeer.engines.rules.assess import Assessment, assess
from raindeer.engines.rules.case_inputs import CaseFile, withholding_rate
from raindeer.engines.rules.inputs import Assumption
from raindeer.engines.rules.params import REFERENCE_TABLES
from raindeer.evals.documents.golden import load_golden
from raindeer.evals.documents.paths import GOLDEN_DIR
from raindeer.evals.seed import load_persona
from raindeer.intake.catalog import document_specs
from raindeer.intake.decisions import proposed_decisions
from raindeer.intake.facts import plan_facts

HA = BenefitCode.HOUSING_ALLOWANCE
YT = BenefitCode.YLEISTUKI
TT = BenefitCode.TOIMEENTULOTUKI
GOLDEN = load_golden(GOLDEN_DIR)


class _Built:
    def __init__(self, name: str) -> None:
        self.persona = load_persona(name)
        self.facts: list[Fact] = []
        self.decisions: dict[str, list[Decision]] = {}
        self.payslips: list[Extraction] = []
        for answer in self.persona.onboarding:
            self._confirm(answer.key, answer.value, None, None, ProvenanceKind.USER, None)
        for document_id in self.persona.documents:
            self._document(document_id)

    def _confirm(
        self,
        key: str,
        value: FactValue,
        valid_from: date | None,
        valid_to: date | None,
        source_type: ProvenanceKind,
        source_id: UUID | None,
    ) -> None:
        month = fact_month(key, valid_from)
        for index, existing in enumerate(self.facts):
            same = existing.key == key and existing.status is FactStatus.CONFIRMED
            if same and fact_month(key, existing.valid_from) == month:
                self.facts[index] = existing.evolve(status=FactStatus.SUPERSEDED)
        self.facts.append(
            Fact(
                id=new_id(),
                user_id=USER,
                origin_event_id=EVENT,
                created_at=AT,
                updated_at=AT,
                key=key,
                value=value,
                valid_from=valid_from,
                valid_to=valid_to,
                status=FactStatus.CONFIRMED,
                source_type=source_type,
                source_id=source_id,
            )
        )

    def _document(self, golden_id: str) -> None:
        golden = GOLDEN[golden_id]
        if golden.expected_failure is not None or golden.type is None:
            return
        assert golden.extraction is not None
        document_id = uuid5(NAMESPACE_URL, f"raindeer-test:{golden_id}")
        model = EXTRACTION_MODELS[golden.type].model_validate(golden.extraction)
        plan = plan_facts(document_specs()[golden.type], model, {})
        for proposed in plan.proposed:
            self._confirm(
                proposed.key,
                proposed.value,
                proposed.valid_from,
                proposed.valid_to,
                ProvenanceKind.DOCUMENT,
                document_id,
            )
        if isinstance(model, KelaDecisionExtraction):
            self.decisions[golden_id] = [
                Decision(
                    id=new_id(),
                    user_id=USER,
                    origin_event_id=EVENT,
                    created_at=AT,
                    updated_at=AT,
                    document_id=document_id,
                    status=DecisionStatus.ACTIVE,
                    **{name: getattr(row, name) for name in row.__dataclass_fields__},
                )
                for row in proposed_decisions(model)
            ]
        if golden.type is DocumentType.PAYSLIP:
            self.payslips.append(
                Extraction(
                    id=new_id(),
                    user_id=USER,
                    origin_event_id=EVENT,
                    created_at=AT,
                    updated_at=AT,
                    document_id=document_id,
                    schema_type=golden.type.value,
                    schema_version=EXTRACTION_SCHEMA_VERSION,
                    payload=model.model_dump(mode="json"),
                    model_alias="raindeer-extract",
                    prompt_version="extract_payslip/v1",
                    parse_path=ParsePath.TEXT_LAYER,
                    status=ExtractionStatus.RECORDED,
                )
            )

    def case(self) -> CaseFile:
        rate = withholding_rate(self.payslips[-1]) if self.payslips else None
        decisions = tuple(d for rows in self.decisions.values() for d in rows)
        return CaseFile(facts=tuple(self.facts), decisions=decisions, withholding_rate=rate)

    def assess(self, month: date | None = None) -> Assessment:
        when = month or self.persona.seeded_on.replace(day=1)
        return assess(self.case(), when, served_parameters(), REFERENCE_TABLES)


# --- Aleksi: Tampere, part-time wages, yleistuki and a revised housing allowance -------------


def test_aleksis_housing_allowance_and_yleistuki_are_paid_from_the_decisions() -> None:
    built = _Built("aleksi")
    revised, yleistuki = (
        built.decisions["aleksi-housing-allowance-revised"],
        (built.decisions["aleksi-yleistuki"]),
    )
    october = built.assess()
    assert october.month == date(2026, 10, 1)

    housing = october.benefit(HA)
    assert housing.status is BenefitStatus.PAID
    assert housing.amount == cents("412.00") and housing.provenance is ProvenanceKind.DOCUMENT
    assert housing.basis[0] == ref(revised[1])

    paid = october.benefit(YT)
    assert paid.status is BenefitStatus.PAID
    assert paid.amount == cents("800.02") and paid.provenance is ProvenanceKind.CALCULATED
    assert paid.basis[0] == ref(yleistuki[0])

    # September: 455 EUR in August, 412 EUR from September.
    assert built.assess(date(2026, 9, 1)).benefit(HA).status is BenefitStatus.CHANGED


def test_aleksis_housing_allowance_differs_from_its_basis_and_yleistuki_reproduces() -> None:
    built = _Built("aleksi")
    august, september = built.decisions["aleksi-housing-allowance-revised"]
    (yleistuki,) = built.decisions["aleksi-yleistuki"]
    by_decision = {r.decision: r for r in built.assess().reproductions}
    assert set(by_decision) == {ref(august), ref(september), ref(yleistuki)}

    # 1 650 EUR: 0,7 x (447 - 0,5 x (1 650 - 761)) = 1,75, under the 15 EUR minimum.
    second = by_decision[ref(september)]
    assert second.month == date(2026, 9, 1)
    assert second.decision_amount == cents("412.00")
    assert second.calculated_amount == Money.zero() and second.differs

    # 905 EUR: 0,7 x (447 - 0,5 x (905 - 761)) = 262,50 against the letter's 455.
    first = by_decision[ref(august)]
    assert first.calculated_amount == cents("262.50") and first.differs

    daily = by_decision[ref(yleistuki)]
    assert daily.per_day and daily.month == date(2026, 5, 1)
    assert daily.decision_amount == daily.calculated_amount == cents("37.21")
    assert not daily.differs


def test_aleksis_toimeentulotuki_is_assessed_with_the_payslips_withholding_rate() -> None:
    built = _Built("aleksi")
    item = built.assess().benefit(TT)
    rate = built.case().withholding_rate
    assert rate is not None and rate.value == Decimal(15031) / Decimal(81250)
    net = item.trace.step("toimeentulotuki.net_income")
    used = next(i for i in net.inputs if i.name == "withholding_rate")
    assert used.sources == rate.sources
    assert Assumption.NET_FROM_PAYSLIP_RATE in item.trace.assumptions
    # October has no income: September's wages 812,50 and yleistuki (computed 393,67) carried
    # forward; net (812,50 + 393,67) x (1 - 150,31 / 812,50) = 983,03, + housing allowance as
    # paid 412 = 1 395,03 against 578,43 + 780 + 25 = 1 383,43.
    assert Assumption.INCOME_CARRIED_FORWARD in item.trace.assumptions
    assert net.result == MoneyValue(value=cents("983.03"))
    assert item.estimate == Money.zero()
    assert item.status is BenefitStatus.NOT_RELEVANT


# --- Sanna: Turku, two part-time jobs, housing allowance ------------------------------------


def test_sanna() -> None:
    built = _Built("sanna")
    october = built.assess()
    (row,) = built.decisions["sanna-housing-allowance"]
    assert october.benefit(HA).status is BenefitStatus.PAID
    assert october.benefit(HA).amount == cents("318.00")
    # Part-time, not receiving yleistuki: September's wages 1 240 carried forward;
    # 37,21 - 620 / 21,5 = 8,37 a day, x 21,5 = 179,96.
    yleistuki = october.benefit(YT)
    assert yleistuki.status is BenefitStatus.MAYBE_ELIGIBLE
    assert yleistuki.amount == cents("179.96")
    # 578,43 + 690 against 1 240 (no payslip: gross as net) + 318.
    social = october.benefit(TT)
    assert social.status is BenefitStatus.NOT_RELEVANT
    assert Assumption.GROSS_AS_NET in social.trace.assumptions
    # Rent 690, no utilities: 0,7 x (447 - 0,5 x (1 240 - 761)) = 145,25 against 318.
    (reproduction,) = october.reproductions
    assert reproduction.decision == ref(row)
    assert reproduction.calculated_amount == cents("145.25") and reproduction.differs


# --- Jari: Helsinki, toimeentulotuki, yleistuki by his answer --------------------------------


def test_jari() -> None:
    built = _Built("jari")
    october = built.assess()
    assert october.benefit(TT).status is BenefitStatus.PAID
    assert october.benefit(TT).amount == cents("312.45")
    # He says he receives yleistuki: no decision, so neither paid nor maybe eligible.
    assert october.benefit(YT).status is BenefitStatus.NOT_RELEVANT
    # September carried forward: wages 512, his other income 551,20 taken as the yleistuki
    # payment and replaced by 37,21 - 256 / 21,5 = 25,30 a day, x 21,5 = 543,95; income
    # 1 055,95 -> 1 056; Helsinki's cap 563; 0,7 x (563 - 0,5 x (1 056 - 761)) = 290,85.
    housing = october.benefit(HA)
    assert housing.status is BenefitStatus.MAYBE_ELIGIBLE
    assert housing.amount == cents("290.85")
    assert Assumption.OTHER_INCOME_IS_YLEISTUKI in housing.trace.assumptions
    rate = built.case().withholding_rate
    assert rate is not None and rate.value == Decimal("0.15")  # 76,80 / 512
    # Toimeentulotuki decisions aren't compared.
    assert october.reproductions == ()
    # November: the October decision ended.
    assert built.assess(date(2026, 11, 1)).benefit(TT).status is BenefitStatus.ENDED


# --- Mikael: Vaasa, full-time work, housing allowance from July ------------------------------


def test_mikael() -> None:
    built = _Built("mikael")
    june = built.assess()
    assert june.month == date(2026, 6, 1)
    for item in june.benefits:
        # No income recorded: nothing estimated, nothing paid yet.
        assert item.status is BenefitStatus.NOT_RELEVANT
        assert item.missing == ("income.earned_monthly_gross",)
    july = built.assess(date(2026, 7, 1))
    assert july.benefit(HA).status is BenefitStatus.PAID
    assert july.benefit(HA).amount == cents("296.00")
    # 2 150 EUR: the deductible 694,50 is above Vaasa's cap 394.
    (reproduction,) = july.reproductions
    assert reproduction.calculated_amount == Money.zero() and reproduction.differs


# --- Iida: Helsinki, a student with Kela benefits in September -------------------------------


def test_iida() -> None:
    built = _Built("iida")
    september = built.assess()
    assert september.month == date(2026, 9, 1)
    assert september.reproductions == ()
    # A student: no yleistuki.
    assert september.benefit(YT).status is BenefitStatus.NOT_RELEVANT
    # September's other income 575,38 (no wages that month), under the full-support income:
    # rent 500 (no utilities) under the cap 563: 0,7 x 500 = 350.
    housing = september.benefit(HA)
    assert housing.status is BenefitStatus.MAYBE_ELIGIBLE and housing.amount == cents("350.00")
    # 578,43 + 500 - (575,38 x 0,98 = 563,87 + 350) = 164,56; the rate 60 / 3 000.
    social = september.benefit(TT)
    assert social.status is BenefitStatus.MAYBE_ELIGIBLE
    assert social.amount == cents("164.56")
